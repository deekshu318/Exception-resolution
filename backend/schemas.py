from pydantic import BaseModel
from typing import Optional


class ResolveRequest(BaseModel):
    note: Optional[str] = None


class ChatRequest(BaseModel):
    question: str
