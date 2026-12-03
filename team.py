import logging
from pathlib import Path
import time
from typing import Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

import agents
from tools import Booking, SERVICES


log = logging.getLogger("garage")
Route = Literal["reception", "marketing", "owner_approval", "finish"]


class TeamState(TypedDict, total=False):
    message: str  # The terminal supplies the request. The supervisor and specialists read it.
    reference: str  # The terminal assigns a reference. Operations uses it when saving.
    booking: dict  # Reception drafts it. Owner approval and Operations read it.
    approved: bool  # Only owner approval sets it. The approval router reads it.
    reply: str  # Specialists or the decline node produce it. The supervisor and terminal read it.
    invoice: str  # Only Operations writes it, after saving. The terminal and web app show it.
    next_role: Route  # The supervisor sets it. The router reads it.
    follow_up: bool  # Reception sets it when a booking still needs details. The front door keeps the message.
    note: str  # Reception's extra word to the customer, e.g. one service per booking. The front door shows it.


class BookingMemory:
    """Remembers each customer's unfinished booking for a few minutes, so a follow-up such as
    "Pavan, XUV700" is read together with "oil change on Monday at 10am" sent just before.
    Each request still runs in its own graph thread; only the customer's words are carried over."""

    def __init__(self, minutes: int = 15):
        self.seconds = minutes * 60
        self.saved: dict[object, tuple[str, float]] = {}

    def combine(self, customer, text: str) -> str:
        earlier, when = self.saved.get(customer, ("", 0.0))
        if earlier and time.monotonic() - when < self.seconds and not text.lstrip().casefold().startswith("book |"):
            return f"{earlier}\n{text}"
        return text

    def update(self, customer, message: str, result: dict) -> None:
        if result.get("follow_up"):
            self.saved[customer] = (message[-800:], time.monotonic())
        else:
            self.saved.pop(customer, None)

    def forget(self, customer) -> None:
        self.saved.pop(customer, None)


class Decision(BaseModel):
    next_role: Literal["reception", "marketing"]
    reason: str = Field(description="One short reason")


SUPERVISOR_PROMPT = """You manage the Garage Desk team. Choose who handles a new message.
- marketing: the OWNER wants a social post, offer or promotion text drafted.
- reception: a CUSTOMER asks a question, wants a price or times, or wants to book.
A customer asking whether there is an offer is reception, not marketing."""


def owner_brief(message: str) -> str | None:
    """Return the brief after an 'Owner:' prefix, or None for a customer message."""
    prefix, colon, brief = message.partition(":")
    return brief.strip() if colon and prefix.strip().casefold() == "owner" else None


def make_supervisor(model=None):
    decider = model.with_structured_output(Decision) if model is not None else None

    def supervisor(state: TeamState) -> dict:
        # Code rules first: they are free, fast and always the same.
        role: Route
        message = state["message"]
        if "reply" in state:
            role, reason = "finish", "request handled"
        elif "booking" in state:
            role, reason = "owner_approval", "validated booking needs a decision"
        elif owner_brief(message) is not None:
            role, reason = "marketing", "owner requested a draft"
        elif decider is None or message.partition("|")[0].strip().casefold() == "book" or                 message.casefold() in ("faq", "services"):
            role, reason = "reception", "customer requested garage help"
        else:
            # Only an unclear new message reaches the model, which must give a reason.
            decision = decider.invoke([("system", SUPERVISOR_PROMPT), ("human", message)])
            role, reason = decision.next_role, "model: " + decision.reason
        log.info("Supervisor selected %s (%s)", role, reason)
        return {"next_role": role}

    return supervisor


def next_role(state: TeamState) -> Route:
    return state["next_role"]


def owner_approval(state: TeamState) -> dict:
    booking = Booking.model_validate(state["booking"])
    decision = interrupt({
        "name": booking.name,
        "car": booking.car,
        "service": booking.service,
        "day": booking.day.isoformat(),
        "slot": booking.slot_label,
        "price": SERVICES[booking.service],
    })
    approved = decision is True
    log.info("Owner %s booking %s", "approved" if approved else "declined", state["reference"])
    return {"approved": approved}


def after_approval(state: TeamState) -> Literal["operations", "decline"]:
    return "operations" if state["approved"] else "decline"


def decline(state: TeamState) -> dict:
    return {"reply": "The owner declined the request. Please try another slot."}


def build_team(database: Path, model=None, connect: bool = False):
    """connect=True turns on the Day 9 adapters (Google Sheet + invoice email) in Operations.
    The tests leave it off so they never write to the real sheet or send mail."""
    def reception(state: TeamState) -> dict:
        return agents.reception(state["message"], database, model)

    def marketing(state: TeamState) -> dict:
        brief = owner_brief(state["message"])
        return agents.marketing(state["message"] if brief is None else brief, model)

    def operations(state: TeamState) -> dict:
        result = agents.operations(database, state["reference"], state["booking"], connect)
        log.info("Operations processed approved booking %s", state["reference"])
        return result

    builder = StateGraph(TeamState)
    builder.add_node("supervisor", make_supervisor(model))
    builder.add_node("reception", reception)
    builder.add_node("marketing", marketing)
    builder.add_node("owner_approval", owner_approval)
    builder.add_node("operations", operations)
    builder.add_node("decline", decline)
    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges("supervisor", next_role, {
        "reception": "reception",
        "marketing": "marketing",
        "owner_approval": "owner_approval",
        "finish": END,
    })
    builder.add_conditional_edges("owner_approval", after_approval)
    for node in ("reception", "marketing", "operations", "decline"):
        builder.add_edge(node, "supervisor")
    return builder.compile(checkpointer=InMemorySaver())
