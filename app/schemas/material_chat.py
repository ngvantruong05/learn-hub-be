from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.generation import TokenUsage


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ChatFeedback(StrEnum):
    NONE = "none"
    HELPFUL = "helpful"
    UNHELPFUL = "unhelpful"


class ChatCitation(BaseModel):
    source_name: str
    section_label: str
    excerpt: str


class ChatHighlightPoint(BaseModel):
    title: str = Field(max_length=120)
    description: str = Field(max_length=500)


class GeneratedChatHighlight(BaseModel):
    title: str
    description: str


class MaterialChatMessage(BaseModel):
    id: str
    material_id: str
    role: ChatRole
    text: str
    citation: ChatCitation | None = None
    highlights: list[ChatHighlightPoint] = []
    feedback: ChatFeedback = ChatFeedback.NONE
    usage: TokenUsage | None = None
    created_at: datetime


class MaterialChatThread(BaseModel):
    material_id: str
    messages: list[MaterialChatMessage]


class AskMaterialRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=2000)


class ChatFeedbackUpdate(BaseModel):
    feedback: ChatFeedback


class MaterialChatExchange(BaseModel):
    user_message: MaterialChatMessage
    assistant_message: MaterialChatMessage


class GeneratedChatReply(BaseModel):
    answer: str
    citation_excerpt: str | None = None
    citation_section: str | None = None
    highlights: list[GeneratedChatHighlight] = []
