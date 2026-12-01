# IntelliSum

**IntelliSum** is a modular, NotebookLM-inspired research and learning workspace. It helps users understand, summarize, compare, and learn from their documents using AI.

It includes a React + TypeScript frontend, FastAPI backend, SQLite storage, document processing, TF-IDF-based source retrieval, source-grounded Q&A, summarization, learning-material generation, and optional web search.

## Technology Stack

- **Frontend:** React, TypeScript, Vite
- **Backend:** Python, FastAPI
- **Database:** SQLite
- **Document Processing:** Format-specific file readers and text extraction
- **Retrieval:** Local TF-IDF-based lexical retrieval
- **AI Integration:** OpenRouter API
- **Text-to-Speech:** Kokoro-FastAPI (local speech generation)
- **Optional Web Search:** Tavily API

## Run on Windows

### Requirements

- Python 3.11 or newer
- Node.js 20 or newer
- Git for Windows (required for Kokoro setup)
- Internet connection for installing dependencies and using external AI services

### 1. Backend Setup

Open PowerShell in the IntelliSum project root directory and run:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
notepad .env
```

Add your own OpenRouter API key inside `backend/.env`:

```env
OPENROUTER_API_KEY=your_api_key_here
OPENROUTER_MODEL=openai/gpt-4o-mini
```

Use a model ID currently available to your OpenRouter account. Never upload your actual `.env` file or API keys to GitHub.

Start the backend:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Backend API documentation:

http://127.0.0.1:8001/docs

### 2. Frontend Setup

Open a second PowerShell terminal in the IntelliSum project root and run:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL, normally:

http://127.0.0.1:5173

## Features

- Multiple notebooks and source management
- Upload support for PDF, DOCX, TXT, Markdown, CSV, JSON, Python, JavaScript, TypeScript, and HTML
- Import readable text from public URLs
- Local TF-IDF-based lexical retrieval without requiring an external embedding model
- Source-grounded question answering with citation markers
- Language-selectable document summarization
- Source comparison
- Summary saving and editing
- Summary Analytics with sentiment breakdown, keywords, keyphrases, and text statistics
- AI Studio generation: flashcards, quizzes, mind maps, reports, slide outlines, and study guides
- Audio Overview with generated speech
- Narrated Video Overview with slide-style MP4 output
- Optional Tavily-powered web search
- Persistent SQLite storage

## Environment Settings

Create a local `.env` file inside the `backend` directory using `.env.example` as a template.

Important settings:

| Variable | Purpose |
|---|---|
| `OPENROUTER_API_KEY` | Required for AI text-generation features |
| `OPENROUTER_MODEL` | OpenRouter model ID |
| `TAVILY_API_KEY` | Optional web search |
| `TTS_PROVIDER` | Speech provider; defaults to `kokoro` |
| `KOKORO_BASE_URL` | Local Kokoro service URL |
| `KOKORO_API_KEY` | Local Kokoro API setting; defaults to `not-needed` |
| `KOKORO_TTS_MODEL` | Kokoro speech model |
| `KOKORO_TTS_VOICE` | Selected Kokoro voice |
| `OPENAI_API_KEY` | Optional key for paid OpenAI speech |
| `OPENAI_BASE_URL` | Optional OpenAI-compatible speech endpoint |
| `OPENAI_TTS_MODEL` | Optional OpenAI speech model |
| `OPENAI_TTS_VOICE` | Optional OpenAI speech voice |
| `DATABASE_URL` | SQLite database connection; defaults to `sqlite:///./lumen.db` |
| `UPLOAD_DIR` | Local upload directory |
| `FRONTEND_ORIGIN` | Frontend origin used by the backend |

Keep all API keys private. Do not commit your actual `.env` file.

## Audio Overview

IntelliSum uses the local Kokoro TTS service by default to generate MP3 audio.

1. Open Audio Overview.
2. Generate the audio.
3. Play it using the in-app audio player.
4. Download the generated MP3 if required.

If Kokoro is unavailable, browser speech can be used as a playback fallback. Browser speech does not create a downloadable MP3.

Local Kokoro speech generation does not require OpenAI speech credits. However, AI script generation still requires a configured OpenRouter API key.

## Summary Analytics

Open **Summary Analytics** from the application navigation.

The analytics workspace includes:

- Sentiment breakdown
- Frequently used keywords and keyphrases
- Word, sentence, and character counts
- Estimated reading time
- Average sentence length
- Lexical diversity
- Editable and savable summary text

Summary generation supports the 44 output languages provided by the application.

Generated summaries are not saved automatically. Click **Save summary** to store them.

**Analytics limitations:** Sentiment analysis uses a lightweight English-word lexicon rather than a trained language-aware model. Keyword and keyphrase extraction are frequency-based, not semantic ranking. Therefore, sarcasm and non-English text may produce inaccurate sentiment results.

## Video Overview

Video Overview generates a short narrated, slide-style MP4.

The process:

1. The configured LLM creates a source-grounded storyboard.
2. The speech provider generates narration.
3. IntelliSum renders branded 16:9 slides.
4. The narration and slides are combined into an MP4.
5. The generated video can be played and downloaded.

This is an AI-narrated slide-style explainer, not a cinematic text-to-video generation system.

Video rendering requires the dependencies listed in `backend/requirements.txt` and a working speech provider. Generated videos are stored locally under `backend/generated_videos/`.

## Free Local Speech with Kokoro (Windows)

Kokoro-FastAPI provides local text-to-speech without OpenAI speech billing.

### Setup

1. Install Git for Windows:
   https://git-scm.com/download/win

2. Install `uv` using PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

3. Close and reopen PowerShell after installation.

4. Open PowerShell in the IntelliSum project root and run:

```powershell
.\tools\Start-Kokoro.ps1
```

The script downloads the separate Kokoro-FastAPI project into `tools/kokoro-fastapi`, creates its own Python 3.12 environment, and starts the local CPU service.

**Important:** Kokoro uses a separate environment from the IntelliSum backend. It does not need to use `backend/.venv`.

On first startup, dependencies and model files may take several minutes to download. Keep the Kokoro terminal open while using Audio Overview or Video Overview.

The default local service address is:

http://127.0.0.1:8880

API documentation:

http://127.0.0.1:8880/docs

### Kokoro Environment Settings

The following settings are used in the backend `.env`:

```env
TTS_PROVIDER=kokoro
KOKORO_BASE_URL=http://127.0.0.1:8880/v1
KOKORO_API_KEY=not-needed
KOKORO_TTS_MODEL=kokoro
KOKORO_TTS_VOICE=af_heart
```

To use the optional paid OpenAI speech provider instead, set `TTS_PROVIDER=openai` and configure the required OpenAI speech settings.

## Test API and Troubleshooting

The application includes a **Test API** button in the top-right corner.

It checks:

- Backend health
- Notebook API availability
- Speech service connectivity

A successful backend connection does not automatically mean AI generation is configured. AI text generation still requires a valid OpenRouter API key.

If changes are made to the project files:

1. Stop the backend and frontend servers.
2. Restart both services.
3. Refresh the browser using `Ctrl + Shift + R`.

The frontend development server expects the backend at `127.0.0.1:8001`.

## Important Limitations and Future Improvements

IntelliSum is a functional research-workspace foundation, not a claim of complete feature parity with Google NotebookLM.

Potential future improvements include:

- OCR for scanned PDFs and image-based documents
- Better extraction of tables, images, and equations
- Semantic vector retrieval and hybrid search
- Improved source citations with page-level references
- More advanced analytics and language-aware sentiment analysis
- User accounts, authentication, and access permissions
- Cloud storage and scalable database infrastructure
- Improved video layouts, subtitles, and narration synchronization
- Retrieval-quality evaluation and answer-quality testing

The web importer currently targets readable public pages and requires additional security hardening before public deployment. Do not expose the development server to the public internet without authentication, rate limiting, upload restrictions, and a security review.

## Security Notes

- Never upload `.env` files or API keys.
- Do not upload local databases containing private information.
- Do not upload virtual environments or dependency folders.
- Keep generated media and temporary files out of the source repository unless intentionally required.
- Review all files before making the repository public.

## Project

**Name:** IntelliSum  
**Type:** AI-powered multilingual research and learning workspace  
**Architecture:** React + FastAPI + SQLite + OpenRouter + Kokoro
