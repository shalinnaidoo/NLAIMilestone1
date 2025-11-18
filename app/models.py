from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class AnswerRequest(BaseModel):
    slug: Optional[str] = None
    field: Optional[str] = None
    q: Optional[str] = None


class Answer(BaseModel):
    answer: str
    source_url: str
    last_updated: str
    slug: Optional[str] = None
    field: Optional[str] = None
    confidence: Optional[float] = None


class SearchResult(BaseModel):
    id: str
    score: float
    slug: str
    field: str
    text: str
    source_url: str


class SearchResponse(BaseModel):
    results: List[SearchResult]



