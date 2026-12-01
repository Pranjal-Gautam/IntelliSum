import re
from openai import OpenAI
from .config import settings

def create_client() -> OpenAI:
    if not settings.openrouter_api_key.strip():
        raise RuntimeError("OPENROUTER_API_KEY is missing. Add it to backend/.env and restart the backend.")
    return OpenAI(base_url=settings.openrouter_base_url, api_key=settings.openrouter_api_key, timeout=120, max_retries=2)

def ask(system_prompt: str, user_prompt: str, json_mode: bool = False) -> str:
    kwargs = {"model": settings.openrouter_model, "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}], "temperature": 0.2, "max_tokens": 4500}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        result = create_client().chat.completions.create(**kwargs)
    except Exception as exc:
        if json_mode:
            kwargs.pop("response_format", None)
            try:
                result = create_client().chat.completions.create(**kwargs)
            except Exception as exc2:
                raise RuntimeError(f"AI provider request failed: {exc2}") from exc2
        else:
            raise RuntimeError(f"AI provider request failed: {exc}") from exc
    return result.choices[0].message.content or ""

def chunks(text: str, size: int = 1100, overlap: int = 120) -> list[str]:
    text = re.sub(r"\r\n?", "\n", text or "").strip()
    if not text:
        return []
    results, current = [], ""
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) > size:
            if current:
                results.append(current)
                current = ""
            for index in range(0, len(paragraph), size - overlap):
                results.append(paragraph[index:index + size])
        elif len(current) + len(paragraph) + 2 > size:
            if current:
                results.append(current)
            current = paragraph
        else:
            current = (current + "\n\n" + paragraph).strip()
    if current:
        results.append(current)
    return results

def retrieve(question: str, sources, limit: int = 7):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    docs = [{"source": source, "text": part} for source in sources for part in chunks(source.content)]
    if not docs:
        return []
    try:
        matrix = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).fit_transform([question] + [doc["text"] for doc in docs])
        scores = cosine_similarity(matrix[0:1], matrix[1:]).ravel()
        ranked = sorted(zip(scores, docs), key=lambda item: item[0], reverse=True)
        return [dict(doc, score=float(score)) for score, doc in ranked[:limit] if score > 0]
    except ValueError:
        return []
