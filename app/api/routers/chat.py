"""The public chatbot endpoint, called by the store's chat window."""
from fastapi import APIRouter, Depends, HTTPException

from app.api.rate_limit import chat_limit
from app.api.schemas import ChatRequest, ChatResponse, TicketDraft
from app.observability.runner import run_chat

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse, dependencies=[Depends(chat_limit)])
def chat(req: ChatRequest) -> ChatResponse:
    """Answer the customer's latest message.

    When `ticket` is set, show it to the customer with a field for their email. Once
    they have checked it, send both to POST /tickets with the conversation.
    """
    try:
        reply = run_chat([(m.role, m.content) for m in req.messages])
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail="The chat is unavailable; please try again."
        ) from exc
    return ChatResponse(
        reply=reply.reply,
        needs_human=reply.ticket is not None,
        asking_for=reply.asking_for,
        ticket=TicketDraft(text=reply.ticket, email=reply.email) if reply.ticket else None,
    )
