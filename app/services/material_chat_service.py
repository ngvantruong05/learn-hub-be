from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.core.exceptions import NotFoundError, TooManyRequestsError
from app.repositories.material_chat_repository import MaterialChatRepository
from app.schemas.material_chat import (
    ChatCitation,
    ChatFeedback,
    ChatHighlightPoint,
    ChatRole,
    MaterialChatExchange,
    MaterialChatMessage,
    MaterialChatThread,
)
from app.services.ai.formulas import repair_formulas
from app.services.ai.gemini import MaterialChatResponder
from app.services.documents.retrieval import select_relevant_chunks
from app.services.material_service import MaterialService

DAY = timedelta(days=1)


@dataclass
class MaterialChatLimits:
    max_per_day: int
    max_context_chars: int


class MaterialChatService:
    def __init__(
        self,
        repository: MaterialChatRepository,
        material_service: MaterialService,
        responder: MaterialChatResponder,
        limits: MaterialChatLimits,
    ):
        self.repository = repository
        self.material_service = material_service
        self.responder = responder
        self.limits = limits

    async def get_thread(self, material_id: str, viewer_id: str) -> MaterialChatThread:
        await self.material_service.get(material_id, viewer_id)
        docs = await self.repository.list_visible(viewer_id, material_id)
        return MaterialChatThread(
            material_id=material_id,
            messages=[MaterialChatMessage.model_validate(doc) for doc in docs],
        )

    async def ask(self, material_id: str, viewer_id: str, question: str) -> MaterialChatExchange:
        since = datetime.now(UTC) - DAY
        if await self.repository.count_billable_since(viewer_id, since) >= self.limits.max_per_day:
            raise TooManyRequestsError(
                f"Bạn đã dùng hết {self.limits.max_per_day} lượt hỏi AI hôm nay, "
                "hãy thử lại vào ngày mai."
            )

        material, source = await self.material_service.load_source(material_id, viewer_id)

        existing = await self.repository.list_visible(viewer_id, material_id, limit=50)
        history = [(doc["role"], doc["text"]) for doc in existing[-6:]]

        if source.chunks is not None:
            # Answers come from the matching text. A PDF kept whole for its figures is not
            # sent again with every question.
            source.data = None
            retrieval_query = _build_retrieval_query(question, history)
            selected, truncated = select_relevant_chunks(
                source.chunks, retrieval_query, self.limits.max_context_chars
            )
            source.chunks = selected
            source.extraction.truncated = source.extraction.truncated or truncated

        result = await self.responder.answer_question(source, material.filename, question, history)

        excerpt = (result.reply.citation_excerpt or "").strip()
        citation = (
            ChatCitation(
                source_name=material.filename,
                section_label=(result.reply.citation_section or "Nội dung tài liệu").strip()[:80],
                excerpt=excerpt[:250],
            )
            if excerpt
            else None
        )

        now = datetime.now(UTC)
        user_doc = {
            "owner_id": viewer_id,
            "material_id": material_id,
            "role": ChatRole.USER.value,
            "text": question,
            "citation": None,
            "highlights": [],
            "feedback": ChatFeedback.NONE.value,
            "usage": None,
            "hidden": False,
            "created_at": now,
        }
        answer_text = (
            repair_formulas(result.reply.answer.strip())
            or "Mình chưa tìm thấy thông tin phù hợp trong tài liệu."
        )
        highlights = [
            ChatHighlightPoint(
                title=repair_formulas(h.title.strip())[:120],
                description=repair_formulas(h.description.strip())[:500],
            )
            for h in result.reply.highlights
            if h.title.strip() and h.description.strip()
        ][:3]
        assistant_doc = {
            "owner_id": viewer_id,
            "material_id": material_id,
            "role": ChatRole.ASSISTANT.value,
            "text": answer_text,
            "citation": citation.model_dump(mode="json") if citation else None,
            "highlights": [h.model_dump(mode="json") for h in highlights],
            "feedback": ChatFeedback.NONE.value,
            "usage": result.usage.model_dump(mode="json"),
            "hidden": False,
            "created_at": now + timedelta(milliseconds=1),
        }
        saved_user, saved_assistant = await self.repository.insert_many([user_doc, assistant_doc])
        return MaterialChatExchange(
            user_message=MaterialChatMessage.model_validate(saved_user),
            assistant_message=MaterialChatMessage.model_validate(saved_assistant),
        )

    async def update_feedback(
        self,
        material_id: str,
        message_id: str,
        viewer_id: str,
        feedback: ChatFeedback,
    ) -> MaterialChatMessage:
        await self.material_service.get(material_id, viewer_id)
        doc = await self.repository.update_feedback(viewer_id, material_id, message_id, feedback)
        if doc is None:
            raise NotFoundError("Không tìm thấy tin nhắn.")
        return MaterialChatMessage.model_validate(doc)

    async def clear_thread(self, material_id: str, viewer_id: str) -> None:
        await self.material_service.get(material_id, viewer_id)
        await self.repository.hide_thread(viewer_id, material_id)


def _build_retrieval_query(question: str, history: list[tuple[str, str]]) -> str:
    # Include the previous user question when the follow-up is short so pronouns resolve
    if len(question) < 60:
        prev_users = [text for role, text in history if role == ChatRole.USER.value]
        if prev_users:
            return f"{prev_users[-1]} {question}"
    return question
