"""RAG-augmented triage: retrieve similar PAST tickets, inject them as
precedent, then triage the new ticket consistently.

Classic RAG shape:  retrieve -> augment prompt -> generate.
"""
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda, RunnableParallel

from app.llm import structured_model
from app.precedent import SimilarTicket, similar_tickets
from app.schemas import TicketTriage


def _format_similar(tickets: list[SimilarTicket]) -> str:
    """Turn retrieved tickets into a readable precedent block for the prompt."""
    if not tickets:
        return "No similar past tickets found."
    return "\n".join(
        f"- (previously categorized as {t.category}) {t.text}" for t in tickets
    )


_RAG_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a senior customer-support triage assistant. "
            "Use the SIMILAR PAST TICKETS as precedent so your triage stays "
            "consistent with how comparable issues were handled - but judge the "
            "new ticket on its own merits; ignore precedent if it doesn't fit.",
        ),
        (
            "human",
            "Similar past tickets:\n{context}\n\n---\nNew ticket to triage:\n{ticket}",
        ),
    ]
)

# The RAG chain in canonical LCEL form.
#   input: {"ticket": "<text>"}
#   - context branch: extract text -> find similar tickets -> format
#   - ticket branch : pass the text through unchanged
#   both keys feed the prompt -> structured model -> TicketTriage
rag_triage_chain = (
    RunnableParallel(
        context=RunnableLambda(lambda x: _format_similar(similar_tickets(x["ticket"]))),
        ticket=RunnableLambda(lambda x: x["ticket"]),
    )
    | _RAG_PROMPT
    | structured_model(TicketTriage)
)
