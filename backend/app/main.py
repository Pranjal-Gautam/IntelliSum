import io
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup
from docx import Document as DocxDocument
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from openai import OpenAI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from pypdf import PdfReader
from .config import settings
from .database import Base, engine, get_db
from .models import Notebook, Source, Artifact
from .schemas import NotebookCreate, ChatRequest, CompareRequest, UrlRequest, GenerateRequest, SummaryAnalysisRequest, SummaryRequest
from .analytics import analyze_summary
from .ai import ask, retrieve, chunks

BACKEND_DIR = Path(__file__).resolve().parents[1]
AUDIO_DIR = BACKEND_DIR / "generated_audio"
VIDEO_DIR = BACKEND_DIR / "generated_videos"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
VIDEO_DIR.mkdir(parents=True, exist_ok=True)

Base.metadata.create_all(bind=engine)
app = FastAPI(title="IntelliSum API", version="1.0.0", description="Source-grounded research and study tools")
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

def notebook_or_404(db: Session, notebook_id: int):
    notebook = db.query(Notebook).filter(Notebook.id == notebook_id).first()
    if not notebook:
        raise HTTPException(404, "Notebook not found")
    return notebook

def serialize_source(source):
    return {"id": source.id, "name": source.name, "kind": source.kind, "url": source.url, "characters": len(source.content), "created_at": source.created_at.isoformat() if source.created_at else None}

def serialize_artifact(artifact):
    audio_url = None
    video_url = None
    try:
        payload = json.loads(artifact.content)
        audio_url = payload.get("_audio_url")
        video_url = payload.get("_video_url")
    except (json.JSONDecodeError, AttributeError, TypeError):
        pass
    return {"id": artifact.id, "kind": artifact.kind, "title": artifact.title, "content": artifact.content,
            "audio_url": audio_url, "video_url": video_url,
            "created_at": artifact.created_at.isoformat() if artifact.created_at else None}

def extract_file(filename: str, raw: bytes) -> str:
    extension = Path(filename).suffix.lower()
    try:
        if extension == ".pdf":
            return "\n\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(raw)).pages).strip()
        if extension == ".docx":
            return "\n\n".join(paragraph.text for paragraph in DocxDocument(io.BytesIO(raw)).paragraphs).strip()
        if extension in {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html"}:
            text = raw.decode("utf-8", errors="replace")
            return BeautifulSoup(text, "html.parser").get_text("\n", strip=True) if extension == ".html" else text.strip()
    except Exception as exc:
        raise HTTPException(400, f"Could not read {filename}: {exc}") from exc
    raise HTTPException(415, "Supported formats: PDF, DOCX, TXT, MD, CSV, JSON, PY, JS, TS, HTML")

def get_speech_client():
    """Return an OpenAI-compatible speech client for local Kokoro by default."""
    provider = (settings.tts_provider or "kokoro").strip().lower()
    if provider == "kokoro":
        return (
            OpenAI(api_key=settings.kokoro_api_key or "not-needed", base_url=settings.kokoro_base_url,
                   timeout=240, max_retries=1),
            settings.kokoro_tts_model,
            settings.kokoro_tts_voice,
        )
    if provider == "openai":
        if not settings.openai_api_key.strip():
            raise RuntimeError("TTS_PROVIDER=openai but OPENAI_API_KEY is missing. Set TTS_PROVIDER=kokoro to use local speech without OpenAI billing.")
        return (
            OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url,
                   timeout=180, max_retries=2),
            settings.openai_tts_model,
            settings.openai_tts_voice,
        )
    raise RuntimeError(f"Unsupported TTS_PROVIDER '{provider}'. Choose 'kokoro' or 'openai'.")


def speech_error_message(exc: Exception) -> str:
    provider = (settings.tts_provider or "kokoro").strip().lower()
    if provider == "kokoro":
        return (f"Could not connect to local Kokoro TTS at {settings.kokoro_base_url}. "
                "Start the local Kokoro service using tools\\Start-Kokoro.ps1, wait for it to finish loading, "
                f"and retry. Details: {exc}")
    return f"OpenAI speech generation failed: {exc}"


@app.get("/api/health")
def health():
    provider = (settings.tts_provider or "kokoro").strip().lower()
    speech_configured = (provider == "kokoro") or (provider == "openai" and bool(settings.openai_api_key.strip()))
    return {"status": "ok", "provider": "OpenRouter", "model": settings.openrouter_model,
            "api_key_configured": bool(settings.openrouter_api_key.strip()),
            "audio_configured": speech_configured, "speech_provider": provider}


@app.get("/api/tts/status")
def tts_status():
    """Check if configured speech generation is available, without generating audio."""
    provider = (settings.tts_provider or "kokoro").strip().lower()
    if provider == "kokoro":
        try:
            url = settings.kokoro_base_url.rstrip("/") + "/audio/voices"
            response = httpx.get(url, timeout=2.5)
            response.raise_for_status()
            body = response.json()
            voices = [item.get("id") for item in body.get("voices", []) if isinstance(item, dict) and item.get("id")]
            return {"provider": "kokoro", "connected": True, "base_url": settings.kokoro_base_url,
                    "model": settings.kokoro_tts_model, "voice": settings.kokoro_tts_voice, "voices": voices[:12]}
        except Exception as exc:
            return {"provider": "kokoro", "connected": False, "base_url": settings.kokoro_base_url,
                    "model": settings.kokoro_tts_model, "voice": settings.kokoro_tts_voice,
                    "message": "Local Kokoro service is not reachable. Start it with tools\\Start-Kokoro.ps1 and wait for model startup.",
                    "detail": str(exc)}
    if provider == "openai":
        configured = bool(settings.openai_api_key.strip())
        return {"provider": "openai", "connected": configured, "configured": configured,
                "message": "OpenAI API key is configured." if configured else "OPENAI_API_KEY is missing."}
    return {"provider": provider, "connected": False, "message": "Unsupported TTS_PROVIDER. Use kokoro or openai."}

@app.get("/api/notebooks")
def list_notebooks(db: Session = Depends(get_db)):
    items = db.query(Notebook).order_by(Notebook.created_at.desc()).all()
    return [{"id": item.id, "title": item.title, "description": item.description, "source_count": len(item.sources), "created_at": item.created_at.isoformat() if item.created_at else None} for item in items]

@app.post("/api/notebooks")
def create_notebook(payload: NotebookCreate, db: Session = Depends(get_db)):
    notebook = Notebook(title=payload.title.strip(), description=payload.description)
    db.add(notebook); db.commit(); db.refresh(notebook)
    return {"id": notebook.id, "title": notebook.title, "description": notebook.description, "sources": [], "artifacts": []}

@app.get("/api/notebooks/{notebook_id}")
def get_notebook(notebook_id: int, db: Session = Depends(get_db)):
    notebook = notebook_or_404(db, notebook_id)
    return {"id": notebook.id, "title": notebook.title, "description": notebook.description, "sources": [serialize_source(source) for source in notebook.sources], "artifacts": [serialize_artifact(artifact) for artifact in notebook.artifacts]}

@app.post("/api/notebooks/{notebook_id}/sources")
async def upload_source(notebook_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    notebook = notebook_or_404(db, notebook_id)
    filename = file.filename or "upload.txt"
    raw = await file.read()
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 20 MB development limit")
    content = extract_file(filename, raw)
    if not content:
        raise HTTPException(400, "No readable text found. Scanned PDFs need OCR, which is not included in this starter.")
    source = Source(notebook_id=notebook.id, name=filename, kind="file", content=content)
    db.add(source); db.commit(); db.refresh(source)
    return serialize_source(source)

@app.post("/api/notebooks/{notebook_id}/sources/url")
async def import_url(notebook_id: int, payload: UrlRequest, db: Session = Depends(get_db)):
    notebook_or_404(db, notebook_id)
    url = str(payload.url)
    if urlparse(url).scheme not in {"http", "https"}:
        raise HTTPException(400, "Only HTTP(S) URLs are supported")
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": "IntelliSum/1.0"}) as client:
            response = await client.get(url)
            response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for element in soup(["script", "style", "nav", "footer", "header", "noscript"]):
            element.decompose()
        content = soup.get_text("\n", strip=True)
        name = soup.title.string.strip() if soup.title and soup.title.string else url
        if not content:
            raise ValueError("No readable text found")
    except Exception as exc:
        raise HTTPException(400, f"Could not import URL: {exc}") from exc
    source = Source(notebook_id=notebook_id, name=name[:300], kind="url", url=url, content=content)
    db.add(source); db.commit(); db.refresh(source)
    return serialize_source(source)

@app.delete("/api/sources/{source_id}")
def delete_source(source_id: int, db: Session = Depends(get_db)):
    source = db.query(Source).filter(Source.id == source_id).first()
    if not source:
        raise HTTPException(404, "Source not found")
    db.delete(source); db.commit()
    return {"deleted": True, "id": source_id}

@app.post("/api/notebooks/{notebook_id}/chat")
def chat(notebook_id: int, payload: ChatRequest, db: Session = Depends(get_db)):
    notebook = notebook_or_404(db, notebook_id)
    if not notebook.sources:
        raise HTTPException(400, "Add at least one source before asking questions.")
    hits = retrieve(payload.question, notebook.sources)
    if not hits:
        raise HTTPException(400, "No relevant passages found. Try a more specific question or add another source.")
    context = "\n\n".join(f"[S{index + 1}] Source: {hit['source'].name} | ID: {hit['source'].id}\nExcerpt:\n{hit['text']}" for index, hit in enumerate(hits))
    system = "You are IntelliSum, a careful research assistant. Answer using ONLY the supplied source excerpts. Cite every material claim with [S1], [S2] markers. If unsupported, say so. Never invent citations. Distinguish facts from inference."
    try:
        answer = ask(system, f"Question: {payload.question}\n\nSOURCE EXCERPTS:\n{context}\n\nGive a helpful structured answer with inline citations.")
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    citations = [{"marker": f"[S{index + 1}]", "source_id": hit["source"].id, "source_name": hit["source"].name, "excerpt": hit["text"][:420]} for index, hit in enumerate(hits)]
    return {"answer": answer, "citations": citations}

@app.post("/api/notebooks/{notebook_id}/summarize")
def summarize(notebook_id: int, payload: SummaryRequest, db: Session = Depends(get_db)):
    """Generate an unsaved, source-grounded summary in the requested language."""
    notebook = notebook_or_404(db, notebook_id)
    if not notebook.sources:
        raise HTTPException(400, "Add at least one source first.")
    language = payload.language.strip()
    context = "\n\n".join(
        f"[S{source.id}] {source.name}:\n{chunks(source.content, 4500)[0]}"
        for source in notebook.sources
    )
    system = (
        "You are IntelliSum, a careful research summarizer. Ground the summary only in the supplied source excerpts. "
        f"Write the entire summary in {language}. Preserve source markers like [S1] exactly, cite claims, and do not invent facts."
    )
    prompt = (
        f"Summarize this notebook in {language}. Include an overview, key ideas, important details, open questions, "
        f"and a short takeaway.\n\nSOURCE EXCERPTS:\n{context}"
    )
    try:
        summary = ask(system, prompt)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"summary": summary, "language": language, "title": f"Summary ({language}) — {notebook.title}", "saved": False}

@app.post("/api/notebooks/{notebook_id}/analytics")
def summary_analytics(notebook_id: int, payload: SummaryAnalysisRequest, db: Session = Depends(get_db)):
    """Analyze the supplied summary without requiring another LLM call."""
    notebook_or_404(db, notebook_id)
    result = analyze_summary(payload.summary)
    result["summary_characters"] = len(payload.summary)
    return result

@app.post("/api/notebooks/{notebook_id}/summaries")
def create_saved_summary(notebook_id: int, payload: SummaryAnalysisRequest, db: Session = Depends(get_db)):
    """Save a newly generated summary only after the user explicitly clicks Save summary."""
    notebook = notebook_or_404(db, notebook_id)
    content = payload.summary.strip()
    if not content:
        raise HTTPException(400, "Summary cannot be empty.")
    artifact = Artifact(
        notebook_id=notebook.id,
        kind="summary",
        title=(payload.title or f"Summary — {notebook.title}").strip()[:300],
        content=content,
    )
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return serialize_artifact(artifact)


@app.put("/api/notebooks/{notebook_id}/summaries/{artifact_id}")
def save_summary(notebook_id: int, artifact_id: int, payload: SummaryAnalysisRequest, db: Session = Depends(get_db)):
    """Persist edits made in the Summary Analytics workspace."""
    notebook_or_404(db, notebook_id)
    artifact = db.query(Artifact).filter(
        Artifact.id == artifact_id,
        Artifact.notebook_id == notebook_id,
        Artifact.kind == "summary",
    ).first()
    if not artifact:
        raise HTTPException(404, "Summary not found")
    artifact.content = payload.summary.strip()
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return serialize_artifact(artifact)

@app.post("/api/notebooks/{notebook_id}/compare")
def compare(notebook_id: int, payload: CompareRequest, db: Session = Depends(get_db)):
    notebook = notebook_or_404(db, notebook_id)
    selected = [source for source in notebook.sources if source.id in payload.source_ids]
    if len(selected) < 2:
        raise HTTPException(400, "Choose at least two sources from this notebook.")
    context = "\n\n".join(f"[S{source.id}] {source.name}:\n{chunks(source.content, 3500)[0]}" for source in selected)
    try:
        result = ask("Compare source evidence carefully. Cite source IDs. Identify agreements, disagreements, unique points, and limitations. Missing information is not necessarily disagreement.", context)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"comparison": result}

PROMPTS = {
    "flashcards": "Create 10 study flashcards. Return JSON {cards:[{front,back}]}",
    "quiz": "Create a 10-question quiz with four options, answer and explanation. Return JSON {questions:[{question,options,answer,explanation}]}",
    "mind_map": "Create a hierarchical mind map. Return JSON {central_topic,branches:[{label,children:[{label,children:[]}]}]}",
    "report": "Create a structured research report. Return JSON {title,sections:[{heading,body}]}",
    "slides": "Create an 8-slide presentation outline. Return JSON {title,slides:[{title,bullets,speaker_notes}]}",
    "study_guide": "Create a concise study guide with concepts, definitions, examples and review questions. Return JSON {title,sections:[{heading,body}]}",
    "audio_script": "Write a clear spoken audio overview narration for one narrator, faithful to the sources. Aim for 2–3 minutes and keep the script under 3,000 characters so it can be converted to speech. Do not include markdown or stage directions. Return JSON {title,script}",
    "video_overview": "Create a polished, source-grounded explainer video storyboard for a narrated slide-style video. Return JSON with fields: title (short), script (one complete spoken narration, 800–2600 characters), slides (5 to 7 objects, each with title, narration, and bullets array of 2–4 short bullets). Make the narration across slides match the script closely, in the selected language. Use clear explanations, a strong opening, 3–5 key ideas, and a concise conclusion. No markdown, no directions for the visuals, no unsupported facts.",
}

@app.post("/api/notebooks/{notebook_id}/generate")
def generate(notebook_id: int, payload: GenerateRequest, db: Session = Depends(get_db)):
    notebook = notebook_or_404(db, notebook_id)
    if not notebook.sources:
        raise HTTPException(400, "Add sources before generating study materials.")
    context = "\n\n".join(f"[S{source.id}] {source.name}:\n{chunks(source.content, 4000)[0]}" for source in notebook.sources)
    prompt = f"Language: {payload.language}\nAdditional instructions: {payload.instructions or 'None'}\n{PROMPTS[payload.kind]}\nUse only the following source context and cite IDs where helpful:\n{context}"
    try:
        content = ask("You are IntelliSum, an expert learning designer. Be accurate, source-grounded, and return valid JSON only.", prompt, json_mode=True)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    artifact = Artifact(notebook_id=notebook.id, kind=payload.kind, title=f"{payload.kind.replace('_', ' ').title()} — {notebook.title}", content=content)
    db.add(artifact); db.commit(); db.refresh(artifact)
    try:
        result = json.loads(content)
    except json.JSONDecodeError:
        result = {"raw": content}
    return {"artifact": serialize_artifact(artifact), "result": result}

@app.get("/api/notebooks/{notebook_id}/artifacts")
def list_artifacts(notebook_id: int, db: Session = Depends(get_db)):
    notebook = notebook_or_404(db, notebook_id)
    return [serialize_artifact(artifact) for artifact in notebook.artifacts]

@app.post("/api/notebooks/{notebook_id}/web-search")
async def web_search(notebook_id: int, payload: ChatRequest, db: Session = Depends(get_db)):
    notebook_or_404(db, notebook_id)
    if not settings.tavily_api_key.strip():
        raise HTTPException(503, "Web search is not configured. Add TAVILY_API_KEY to backend/.env.")
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post("https://api.tavily.com/search", json={"api_key": settings.tavily_api_key, "query": payload.question, "search_depth": "advanced", "max_results": 5, "include_answer": True})
            response.raise_for_status()
            data = response.json()
    except Exception as exc:
        raise HTTPException(502, f"Web search failed: {exc}") from exc
    for item in data.get("results", []):
        source = Source(notebook_id=notebook_id, name=(item.get("title") or item.get("url") or "Web result")[:300], kind="web", url=item.get("url"), content=f"URL: {item.get('url', '')}\n\n{item.get('content', '')}")
        db.add(source)
    db.commit()
    return {"answer": data.get("answer"), "results": [{"title": item.get("title"), "url": item.get("url"), "content": item.get("content")} for item in data.get("results", [])]}


@app.post("/api/notebooks/{notebook_id}/audio")
def generate_audio(notebook_id: int, db: Session = Depends(get_db)):
    """Convert the latest generated audio overview script into a playable MP3."""
    notebook_or_404(db, notebook_id)
    artifact = (db.query(Artifact)
        .filter(Artifact.notebook_id == notebook_id, Artifact.kind == "audio_script")
        .order_by(Artifact.created_at.desc(), Artifact.id.desc()).first())
    if not artifact:
        raise HTTPException(400, "Generate an Audio Overview script first.")
    # By default this uses local Kokoro; OpenAI billing is not needed.
    try:
        speech_client, speech_model, speech_voice = get_speech_client()
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    try:
        payload = json.loads(artifact.content)
        script = (payload.get("script") or "").strip()
    except (json.JSONDecodeError, AttributeError):
        script = artifact.content.strip()
        payload = {"title": artifact.title, "script": script}
    if not script:
        raise HTTPException(400, "The audio overview script is empty. Generate it again.")
    if len(script) > 4000:
        raise HTTPException(400, "The generated script is too long for one speech request. Add guidance such as 'keep the audio overview under 2,500 characters' and regenerate it.")
    filename = f"audio_overview_{notebook_id}_{artifact.id}.mp3"
    output_path = AUDIO_DIR / filename
    try:
        speech = speech_client.audio.speech.create(
            model=speech_model,
            voice=speech_voice,
            input=script,
            response_format="mp3",
        )
        speech.stream_to_file(str(output_path))
        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise RuntimeError("The speech service returned no audio data.")
    except Exception as exc:
        raise HTTPException(502, speech_error_message(exc)) from exc
    payload["_audio_url"] = f"/api/audio/{filename}"
    artifact.content = json.dumps(payload, ensure_ascii=False)
    db.add(artifact)
    db.commit()
    return {"audio_url": payload["_audio_url"], "filename": filename, "message": "Audio overview created."}


@app.get("/api/audio/{filename}")
def serve_audio(filename: str):
    # Only serve files generated by this app; reject traversal and unexpected extensions.
    if Path(filename).name != filename or not filename.endswith(".mp3"):
        raise HTTPException(400, "Invalid audio filename.")
    path = AUDIO_DIR / filename
    if not path.is_file():
        raise HTTPException(404, "Audio file not found. Generate an Audio Overview first.")
    return FileResponse(path, media_type="audio/mpeg", headers={"Content-Disposition": f'inline; filename="{filename}"'})


def _load_video_font(size: int, bold: bool = False):
    from PIL import ImageFont
    candidates = (
        ["C:/Windows/Fonts/seguisb.ttf", "C:/Windows/Fonts/arialbd.ttf", "DejaVuSans-Bold.ttf"]
        if bold else
        ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf", "DejaVuSans.ttf"]
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap_video_text(draw, text: str, font, max_width: int):
    words = re.sub(r"\s+", " ", str(text or "")).strip().split(" ")
    lines, current = [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and draw.textlength(candidate, font=font) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _render_video_slide(path: Path, title: str, bullets: list[str], index: int, total: int, video_title: str):
    """Render a clean 16:9 slide frame with Pillow; the backend later times it to narration."""
    from PIL import Image, ImageDraw
    width, height = 1280, 720
    image = Image.new("RGB", (width, height))
    gradient = ImageDraw.Draw(image)
    # Rich indigo-to-teal vertical gradient, consistent with IntelliSum's workspace.
    top = (19, 18, 43)
    bottom = (13, 39, 48)
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(top[c] * (1-t) + bottom[c] * t) for c in range(3))
        gradient.line((0, y, width, y), fill=color)
    draw = ImageDraw.Draw(image, "RGBA")
    draw.ellipse((935, -215, 1450, 300), fill=(139, 92, 246, 40))
    draw.ellipse((-180, 515, 280, 940), fill=(45, 212, 191, 22))
    draw.rounded_rectangle((68, 56, 1212, 666), radius=28, fill=(14, 16, 34, 170), outline=(180, 160, 255, 52), width=2)
    small = _load_video_font(18, True)
    title_font = _load_video_font(45 if len(title) < 40 else 38, True)
    bullet_font = _load_video_font(25, False)
    footer_font = _load_video_font(15, False)
    accent = (160, 140, 255, 255)
    draw.rounded_rectangle((105, 91, 350, 129), radius=17, fill=(167, 139, 250, 34), outline=(167, 139, 250, 120), width=1)
    draw.text((124, 99), f"INTELLISUM  •  VIDEO OVERVIEW", font=small, fill=accent)
    # Wrap title to two lines maximum.
    title_lines = _wrap_video_text(draw, title or video_title or "Key ideas", title_font, 1040)[:2]
    y = 163
    for line in title_lines:
        draw.text((106, y), line, font=title_font, fill=(248, 247, 255, 255), stroke_width=0)
        y += 58
    y += 19
    safe_bullets = bullets[:4] if bullets else ["A clear explanation of the central idea", "Key takeaways grounded in your sources"]
    for j, bullet in enumerate(safe_bullets):
        if y > 555:
            break
        draw.ellipse((111, y+6, 126, y+21), fill=(105, 224, 189, 255))
        lines = _wrap_video_text(draw, bullet, bullet_font, 970)[:2]
        for line in lines:
            draw.text((148, y), line, font=bullet_font, fill=(217, 218, 238, 255))
            y += 34
        y += 18
    draw.line((106, 613, 1174, 613), fill=(255, 255, 255, 35), width=1)
    draw.text((107, 628), "AI-GENERATED EXPLAINER  •  SOURCE-GROUNDED STORYBOARD", font=footer_font, fill=(156, 157, 184, 255))
    draw.text((1105, 625), f"{index:02d} / {total:02d}", font=footer_font, fill=(194, 184, 230, 255))
    image.save(path, format="PNG", optimize=True)


@app.post("/api/notebooks/{notebook_id}/video")
def generate_video(notebook_id: int, db: Session = Depends(get_db)):
    """Render the latest AI video storyboard into a narrated MP4 explainer video."""
    notebook_or_404(db, notebook_id)
    artifact = (db.query(Artifact)
        .filter(Artifact.notebook_id == notebook_id, Artifact.kind == "video_overview")
        .order_by(Artifact.created_at.desc(), Artifact.id.desc()).first())
    if not artifact:
        raise HTTPException(400, "Generate a Video Overview storyboard first.")
    try:
        payload = json.loads(artifact.content)
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(400, "The video storyboard is not valid JSON. Generate Video Overview again.")
    existing_url = payload.get("_video_url")
    if existing_url and (VIDEO_DIR / Path(existing_url).name).is_file():
        return {"video_url": existing_url, "filename": Path(existing_url).name, "message": "Video Overview is ready."}
    # Video narration uses the same local Kokoro speech service by default.
    try:
        speech_client, speech_model, speech_voice = get_speech_client()
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    script = str(payload.get("script") or "").strip()
    slides = payload.get("slides") if isinstance(payload.get("slides"), list) else []
    # Normalize slide data and support older/partial model responses gracefully.
    normalized = []
    for slide in slides[:8]:
        if not isinstance(slide, dict):
            continue
        title = str(slide.get("title") or f"Key idea {len(normalized)+1}").strip()[:140]
        bullets = slide.get("bullets") or []
        if isinstance(bullets, str):
            bullets = [line.strip(" •-\t") for line in bullets.splitlines() if line.strip()]
        bullets = [str(item).strip()[:240] for item in bullets if str(item).strip()][:4] if isinstance(bullets, list) else []
        narration = str(slide.get("narration") or "").strip()
        normalized.append({"title": title, "bullets": bullets, "narration": narration})
    if not script and normalized:
        script = " ".join(item["narration"] for item in normalized if item["narration"])
    if not script:
        raise HTTPException(400, "No narration was found in the storyboard. Regenerate Video Overview.")
    if len(script) > 4000:
        raise HTTPException(400, "Video narration exceeds the speech provider's 4,000-character limit. Regenerate with a shorter video overview.")
    if not normalized:
        pieces = [part.strip() for part in re.split(r"(?<=[.!?])\s+", script) if part.strip()]
        if not pieces:
            pieces = [script]
        group_size = max(1, (len(pieces)+4)//5)
        for idx in range(0, len(pieces), group_size):
            segment = " ".join(pieces[idx:idx+group_size])
            normalized.append({"title": f"Key idea {len(normalized)+1}", "bullets": [segment[:180]], "narration": segment})
    if len(normalized) > 8:
        normalized = normalized[:8]
    try:
        from PIL import Image  # noqa: F401 - verifies Pillow is installed
        import imageio_ffmpeg
        from mutagen.mp3 import MP3
    except ImportError as exc:
        raise HTTPException(503, "Video dependencies are missing. In backend run: pip install -r requirements.txt, then restart the backend.") from exc
    work_dir = VIDEO_DIR / f"notebook_{notebook_id}_artifact_{artifact.id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    audio_path = work_dir / "narration.mp3"
    output_path = VIDEO_DIR / f"intellisum_video_overview_{notebook_id}_{artifact.id}.mp4"
    try:
        speech = speech_client.audio.speech.create(model=speech_model, voice=speech_voice, input=script, response_format="mp3")
        speech.stream_to_file(str(audio_path))
        if not audio_path.is_file() or audio_path.stat().st_size == 0:
            raise RuntimeError("The speech service returned no audio data.")
    except Exception as exc:
        raise HTTPException(502, speech_error_message(exc)) from exc
    try:
        duration = float(MP3(str(audio_path)).info.length)
        if duration <= 0:
            raise ValueError("Could not read MP3 duration")
    except Exception:
        duration = max(5.0, len(script.split()) / 2.35)
    total_weight = sum(max(1, len(item["narration"].split())) for item in normalized)
    concat_path = work_dir / "slides.ffconcat"
    concat_lines = ["ffconcat version 1.0"]
    for index, slide in enumerate(normalized, 1):
        image_path = work_dir / f"slide_{index:02d}.png"
        _render_video_slide(image_path, slide["title"], slide["bullets"], index, len(normalized), payload.get("title") or notebook.title)
        weight = max(1, len(slide["narration"].split()))
        slide_duration = (duration + 0.6) * weight / total_weight
        safe_path = image_path.resolve().as_posix().replace("'", "'\\''")
        concat_lines.append(f"file '{safe_path}'")
        concat_lines.append(f"duration {slide_duration:.3f}")
    # The concat demuxer needs the last frame repeated so the last duration is respected.
    last_safe_path = (work_dir / f"slide_{len(normalized):02d}.png").resolve().as_posix().replace("'", "'\\''")
    concat_lines.append(f"file '{last_safe_path}'")
    concat_path.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    try:
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        command = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-i", str(audio_path), "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p,fps=24", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(output_path)]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=600)
        if completed.returncode != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
            details = (completed.stderr or "ffmpeg produced no output")[-1800:]
            raise RuntimeError(details)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "Video rendering timed out. Try generating a shorter video overview.") from exc
    except Exception as exc:
        raise HTTPException(502, f"Could not render the MP4 video: {exc}") from exc
    payload["_video_url"] = f"/api/video/{output_path.name}"
    artifact.content = json.dumps(payload, ensure_ascii=False)
    db.add(artifact)
    db.commit()
    return {"video_url": payload["_video_url"], "filename": output_path.name, "message": "Narrated Video Overview created."}


@app.get("/api/video/{filename}")
def serve_video(filename: str):
    if Path(filename).name != filename or not filename.endswith(".mp4"):
        raise HTTPException(400, "Invalid video filename.")
    path = VIDEO_DIR / filename
    if not path.is_file():
        raise HTTPException(404, "Video file not found. Generate a Video Overview first.")
    return FileResponse(path, media_type="video/mp4", headers={"Content-Disposition": f'inline; filename="{filename}"'})

@app.get("/")
def root():
    return {"name": "IntelliSum", "docs": "/docs"}
