from fastapi import APIRouter, status

from app.api.deps import CurrentUser, MaterialChatServiceDep
from app.schemas.material_chat import (
    AskMaterialRequest,
    ChatFeedbackUpdate,
    MaterialChatExchange,
    MaterialChatMessage,
    MaterialChatThread,
)

router = APIRouter(prefix="/materials/{material_id}/chat", tags=["material-chat"])


@router.get("", response_model=MaterialChatThread)
async def get_material_chat(
    material_id: str, current_user: CurrentUser, service: MaterialChatServiceDep
):
    return await service.get_thread(material_id, current_user.uid)


@router.post("/messages", response_model=MaterialChatExchange, status_code=status.HTTP_201_CREATED)
async def ask_material_question(
    material_id: str,
    payload: AskMaterialRequest,
    current_user: CurrentUser,
    service: MaterialChatServiceDep,
):
    return await service.ask(material_id, current_user.uid, payload.question)


@router.patch("/messages/{message_id}/feedback", response_model=MaterialChatMessage)
async def update_chat_message_feedback(
    material_id: str,
    message_id: str,
    payload: ChatFeedbackUpdate,
    current_user: CurrentUser,
    service: MaterialChatServiceDep,
):
    return await service.update_feedback(
        material_id, message_id, current_user.uid, payload.feedback
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_material_chat(
    material_id: str, current_user: CurrentUser, service: MaterialChatServiceDep
):
    await service.clear_thread(material_id, current_user.uid)
