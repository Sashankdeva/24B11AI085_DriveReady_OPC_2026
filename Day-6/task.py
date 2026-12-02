r"""Day-6 · LangGraph workflow

Generated from the notebook next to this file. Run from this folder:
    ..\.venv\Scripts\python.exe task.py
"""


# # Day 6 · Garage Desk: workflows, planning and LangGraph
#
# **Today:** turn the Day 5 paper drawing into a LangGraph workflow. A classifier with `Literal` intents decides the route, a conditional edge sends the message to the right node, and every branch is tested with streamed output.
#
# ```mermaid
# flowchart TD
#     Start([Start]) --> C{Classify the message}
#     C -->|question| Q[Answer with tools]
#     C -->|booking| B[Draft the booking]
#     C -->|other| O[Explain available help]
#     Q --> End([End])
#     B --> End
#     O --> End
# ```

import os
import sys

IN_COLAB = "google.colab" in sys.modules
if IN_COLAB:  # Colab: install the SDK and read the key from Secrets
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "langchain", "langchain-groq", "langgraph", "chromadb"], check=True)
    from google.colab import userdata
    os.environ["GROQ_API_KEY"] = userdata.get("GROQ_API_KEY")
else:  # VS Code / terminal: read the project's .env (never printed, never committed)
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
assert os.getenv("GROQ_API_KEY"), "Add GROQ_API_KEY to Colab Secrets or to the project's .env"
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

from langchain_groq import ChatGroq

llm = ChatGroq(model=MODEL, temperature=0.2, max_retries=6)  # retries wait out Groq's per-minute limit
print("Model:", MODEL)

from datetime import date, timedelta

SERVICES = {"oil change": 1500, "car wash": 500, "basic inspection": 800}  # rupees
SLOTS = ("09:00", "11:00", "14:00")


def demo_day() -> date:
    """Tomorrow, or Monday if tomorrow is Sunday (the garage is closed on Sundays)."""
    day = date.today() + timedelta(days=1)
    return day + timedelta(days=1) if day.weekday() == 6 else day

from datetime import datetime, time

from langchain_core.tools import tool


@tool
def get_price(service: str) -> str:
    """Look up the fixed price in rupees for one garage service.

    Args:
        service: "oil change", "car wash" or "basic inspection"
    """
    name = service.strip().casefold()
    if name not in SERVICES:
        return f"'{service}' is not on the service list. We offer: {', '.join(SERVICES)}."
    return f"{name}: Rs {SERVICES[name]}"


@tool
def get_slots(day: date) -> str:
    """List the appointment times the garage offers on a date (YYYY-MM-DD).
    The owner still approves each booking."""
    now = datetime.now()
    if day < now.date():
        return f"{day} has already passed."
    if day.weekday() == 6:
        return f"The garage is closed on Sundays ({day})."
    times = [s for s in SLOTS if day > now.date() or time.fromisoformat(s) > now.time()]
    return f"Times offered on {day}: {', '.join(times)}." if times else f"No times are left on {day}."

FACTS = {
    "hours": "The garage opens Monday to Saturday from 09:00 to 17:00.",
    "sunday": "The garage is closed on Sundays.",
    "oil-change-price": "The price for an oil change is Rs 1500.",
    "wash-price": "The price for a car wash is Rs 500.",
    "inspection-price": "The price for a basic inspection is Rs 800.",
    "booking-times": "The garage offers three appointment times: 09:00, 11:00, and 14:00.",
    "slot-availability": "Each date and time can hold one confirmed appointment. Reception checks the schedule before offering approval.",
    "car-details": "Provide your name, car model, requested service, date, and preferred time when booking.",
    "approval": "The garage owner reviews each booking before it is confirmed and saved.",
    "declined-bookings": "A declined booking leaves the requested slot open.",
    "confirmation": "After approval and a successful save, Operations returns a booking reference.",
    "drop-off": "For drop-off, bring your car and your booking reference to reception at the confirmed appointment time.",
    "cancellation": "To cancel a confirmed booking, contact the garage owner.",
    "rescheduling": "Contact reception to request a new time for a confirmed appointment.",
    "unlisted-services": "For repairs or services outside the listed menu, such as painting, AC or tyres, ask the garage owner directly.",
}

import chromadb

client = chromadb.EphemeralClient()  # in memory, like Colab: rebuilt on every run
faq = client.get_or_create_collection("garage_faq", configuration={"hnsw": {"space": "cosine"}})
faq.upsert(ids=list(FACTS), documents=list(FACTS.values()))  # one fact per chunk
print(faq.count(), "facts indexed")


@tool
def search_faq(question: str) -> str:
    """Search the garage's policies: opening hours, Sunday closure, service prices,
    appointment times, slot availability, details needed to book, owner approval,
    declined bookings, booking references, drop-off, cancellation, rescheduling and
    services that are not on the list. Use it for rules and policies; use get_price
    for a price and get_slots for the times on a date.

    Args:
        question: the customer's whole question in their own words, not keywords
    """
    found = faq.query(query_texts=[question], n_results=3, include=["documents", "distances"])
    passages = [f"[{key}] {text}" for key, text, distance in
                zip(found["ids"][0], found["documents"][0], found["distances"][0]) if distance < 0.7]
    return "\n".join(passages) if passages else "No matching policy. Say you'll check with the owner."

# ## The state: what the workflow carries

from typing import Literal, TypedDict


class GarageState(TypedDict, total=False):
    message: str  # the customer's message
    intent: Literal["question", "booking", "other"]  # set by classify
    booking: dict  # set by draft_booking when all details are valid
    reply: str  # set by whichever node answers

# ## The router: a classifier with `Literal` intents

import re

from pydantic import BaseModel, Field, ValidationError, field_validator


class Intent(BaseModel):
    intent: Literal["question", "booking", "other"]


classifier = llm.with_structured_output(Intent)
CLASSIFY_PROMPT = """Classify the garage customer's message.
question: asks about prices, hours, times or policies.
booking: wants an appointment or gives booking details.
other: anything else (greetings, unrelated topics).
Examples: "How much is a car wash?" -> question; "Book an oil change for my i20 on Friday at 11" -> booking;
"Can you recommend a good movie?" -> other"""


def classify(state: GarageState) -> dict:
    return {"intent": classifier.invoke([("system", CLASSIFY_PROMPT), ("human", state["message"])]).intent}

# ## The nodes

from langchain.agents import create_agent

answerer = create_agent(llm, tools=[get_price, get_slots, search_faq], system_prompt=(
    "You are the Garage Desk front desk. Use the tools; never guess. Cite policy IDs in brackets. "
    "If the tools don't answer, say you'll check with the owner. If a time is asked without a date, "
    f"ask which date. Reply in under 60 words. Today is {date.today():%A %Y-%m-%d}."))


class BookingRequest(BaseModel):
    name: str | None = Field(None, description="Customer's name, only if they gave it")
    car: str | None = Field(None, description="Car model, e.g. Swift")
    service: str | None = Field(None, description="oil change, car wash or basic inspection")
    day: str | None = Field(None, description="Date as YYYY-MM-DD, only if the customer gave a day")
    slot: str | None = Field(None, description="Time only, as 24-hour HH:MM, e.g. 14:00; never a date")

    @field_validator("slot")
    @classmethod
    def time_only(cls, value):
        """Models sometimes return '2026-12-05 11:00' or '9am'; keep a 24-hour HH:MM time."""
        text = (value or "").strip().casefold()
        if match := re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b", text):
            return f"{int(match[1]) % 12 + (12 if match[3] == 'p' else 0):02d}:{match[2] or '00'}"
        times = re.findall(r"\b(\d{1,2}):(\d{2})\b", text)
        return f"{int(times[-1][0]):02d}:{times[-1][1]}" if times else value


class Booking(BaseModel):
    name: str = Field(min_length=1)
    car: str = Field(min_length=1)
    service: Literal["oil change", "car wash", "basic inspection"]
    day: date
    slot: Literal["09:00", "11:00", "14:00"]


extractor = llm.with_structured_output(BookingRequest)


def answer_question(state: GarageState) -> dict:
    return {"reply": answerer.invoke({"messages": [("user", state["message"])]})["messages"][-1].text}


def draft_booking(state: GarageState) -> dict:
    request = extractor.invoke([
        ("system", f"Extract booking details. Today is {date.today():%A %Y-%m-%d}. Resolve relative dates to "
                   "YYYY-MM-DD and times to 24-hour HH:MM. Leave missing values null."),
        ("human", state["message"])])
    missing = [field for field, value in request.model_dump().items() if not value]
    if missing:
        return {"reply": f"Happy to help! Please tell me your {', '.join(missing)}."}
    try:
        booking = Booking.model_validate(request.model_dump())
    except ValidationError as error:
        return {"reply": "Please check: " + "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in error.errors())}
    if booking.day < date.today() or booking.day.weekday() == 6:
        return {"reply": "Please choose a future day from Monday to Saturday."}
    return {"booking": booking.model_dump(mode="json"),
            "reply": f"Draft ready for the owner: {booking.service} for {booking.name}'s {booking.car} on "
                     f"{booking.day} at {booking.slot} (Rs {SERVICES[booking.service]}). The owner confirms it."}


def other(state: GarageState) -> dict:  # plain Python: no model needed
    return {"reply": "I can help with prices, opening hours, our policies and booking an oil change, "
                     "car wash or basic inspection."}

# ## The graph: 4 nodes and 1 conditional edge

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

builder = StateGraph(GarageState)
builder.add_node("classify", classify)
builder.add_node("question", answer_question)
builder.add_node("booking", draft_booking)
builder.add_node("other", other)
builder.add_edge(START, "classify")
builder.add_conditional_edges("classify", lambda state: state["intent"],
                              {"question": "question", "booking": "booking", "other": "other"})
for node in ("question", "booking", "other"):
    builder.add_edge(node, END)
graph = builder.compile(checkpointer=InMemorySaver())

# ## See it: compare with the paper drawing

mermaid = graph.get_graph().draw_mermaid()
try:
    from IPython.display import Image, display

    display(Image(graph.get_graph().draw_mermaid_png()))  # rendered by the mermaid.ink web service
except Exception as error:
    print(f"Could not render a picture ({type(error).__name__}); here is the Mermaid text:\n")
    print(mermaid)

# ## Test every path, streamed

EXAMPLES = [
    ("Are you open on Sunday, and what does a car wash cost?", "question"),
    (f"I'm Asha, please book an oil change for my Swift on {demo_day()} at 9am", "booking"),
    ("book a wash for my car", "booking"),
    ("Hello! Who won the match yesterday?", "other"),
]
checks = []
for number, (message, expected) in enumerate(EXAMPLES):
    print(f"\n>>> {message}")
    route = None
    for update in graph.stream({"message": message}, {"configurable": {"thread_id": f"t{number}"}},
                               stream_mode="updates"):
        for node, values in update.items():
            print(f"[{node}] {values}")
            route = values.get("intent", route)
    checks.append((message, expected, route))

print("\nRouting check")
for message, expected, route in checks:
    print(f"{'PASS' if route == expected else 'FAIL'} | expected {expected:<8} got {route:<8} | {message}")

# ## Before Day 7: where the owner must say yes
#
# A booking is only a **draft** here. On Day 7 the graph pauses at `owner_approval` before anything is saved, and only a *yes* lets Operations save it and confirm it. Bulk discounts and services outside the menu also need the owner's answer.
