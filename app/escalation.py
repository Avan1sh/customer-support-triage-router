"""Escalation detector - a fast, cheap LLM check for senior-human signals.

Cost-discipline lesson: this is a near-binary judgment that runs on EVERY
ticket, so we use a SMALLER/CHEAPER model than the main triage. Big models
for hard reasoning, small models for filters/classifiers.
"""
import os

from langchain_core.prompts import ChatPromptTemplate

from app.config import GROQ_MODEL
from app.llm import structured_model
from app.schemas import EscalationDecision

# Cost-vs-reliability lesson (real bug we hit): a small model returned "False"
# (string) instead of false (bool), breaking schema validation. So we default to
# the triage model. openai/gpt-oss-20b is cheaper and enforces the schema; run
# the eval before switching GROQ_DETECTOR_MODEL to it.
_DETECTOR_MODEL = os.getenv("GROQ_DETECTOR_MODEL") or GROQ_MODEL

_detector = structured_model(EscalationDecision, model=_DETECTOR_MODEL)

_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You decide whether a customer-support ticket needs SENIOR-HUMAN "
            "escalation beyond normal queue routing. Escalate ONLY for genuine "
            "signals: explicit anger or insults, churn threats ('canceling', "
            "'switching providers'), legal/regulatory threats, public-shaming "
            "threats, repeated contact (e.g. 'third time'), or known VIP. "
            "Calm tickets - EVEN Critical technical ones - usually do not need "
            "escalation; they need fast normal handling. "
            "IMPORTANT: when filling the 'signals' field, copy values EXACTLY "
            "from the allowed enum; do not paraphrase or invent new labels.",
        ),
        ("human", "Ticket:\n{ticket}"),
    ]
)

escalation_chain = _PROMPT | _detector
