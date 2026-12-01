from pydantic import BaseModel, Field, HttpUrl
from typing import Literal

class NotebookCreate(BaseModel):
    title: str = Field(default="Untitled notebook", min_length=1, max_length=180)
    description: str = ""

class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=6000)

class CompareRequest(BaseModel):
    source_ids: list[int] = Field(min_length=2)

class UrlRequest(BaseModel):
    url: HttpUrl

class GenerateRequest(BaseModel):
    kind: Literal["flashcards", "quiz", "mind_map", "report", "slides", "study_guide", "audio_script", "video_overview"]
    instructions: str = ""
    language: str = "English"


class SummaryAnalysisRequest(BaseModel):
    summary: str = Field(min_length=1, max_length=100000)
    title: str | None = Field(default=None, max_length=300)


class SummaryRequest(BaseModel):
    language: str = Field(default="English", min_length=2, max_length=80)
