from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]

class Settings(BaseSettings):
    openrouter_api_key: str = ""
    openrouter_model: str = "openai/gpt-4o-mini"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    tavily_api_key: str = ""
    # Local, no-per-request-billing speech provider. Run Kokoro-FastAPI on localhost:8880.
    tts_provider: str = "kokoro"
    kokoro_base_url: str = "http://127.0.0.1:8880/v1"
    kokoro_api_key: str = "not-needed"
    kokoro_tts_model: str = "kokoro"
    kokoro_tts_voice: str = "af_heart"
    # Optional fallback provider. Used only when TTS_PROVIDER=openai.
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_tts_model: str = "tts-1"
    openai_tts_voice: str = "alloy"
    database_url: str = "sqlite:///./lumen.db"
    upload_dir: str = "./uploads"
    frontend_origin: str = "http://localhost:5173"
    model_config = SettingsConfigDict(env_file=str(BASE_DIR / ".env"), env_file_encoding="utf-8", extra="ignore")

settings = Settings()
