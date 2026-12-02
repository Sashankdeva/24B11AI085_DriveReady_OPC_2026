r"""Day-5 · Memory and RAG

Generated from the notebook next to this file. Run from this folder:
    ..\.venv\Scripts\python.exe task.py
"""


# # Day 5 · Garage Desk: memory and RAG, an agent that remembers and looks things up
#
# **Today:** the Day 4 facts go into a ChromaDB collection, one fact per chunk, behind a `search_faq` tool. The Day 4 agent gets that tool plus a **checkpointer**, so each customer thread keeps its own memory. Then the sign-off: run all the tests and reach at least **80%**.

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
MODEL = "openai/gpt-oss-120b"

from langchain_groq import ChatGroq

llm = ChatGroq(model=MODEL, temperature=0.2, max_retries=6)  # retries wait out Groq's per-minute limit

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

# ## The knowledge: 15 facts, one chunk each
#
# The cell reads `../Day-4/garage_facts.txt` when it exists; in Colab, upload that file or use the copy below.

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

from pathlib import Path

facts_file = Path("../Day-4/garage_facts.txt")
if facts_file.exists():
    FACTS = dict(tuple(p.strip() for p in line.split("|", 1))
                 for line in facts_file.read_text(encoding="utf-8").splitlines() if "|" in line)
print(len(FACTS), "facts")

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

print(search_faq.invoke({"question": "What are your cancellation rules?"}))
print("---")
print(search_faq.invoke({"question": "Do you sell pizza?"}))

# ## The agent: Day 4 tools + `search_faq` + a checkpointer

from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

RULES = f"""You are the Garage Desk front desk. Today is {date.today():%A %Y-%m-%d}.
- Use search_faq for policies. Answer in the policy's own words and cite its ID in brackets, e.g. [hours].
- Use get_price for prices and get_slots for times. Write prices like Rs 1500, without commas.
- A weekday name means the next such date from today: check it with get_slots instead of asking.
  Only if no day is given at all, ask which date.
- Remember what the customer told you in this conversation.
- If the tools don't answer, say "I'll check with the owner."
- Never confirm a booking: the owner approves it. Reply in under 60 words."""
agent = create_agent(llm, tools=[get_price, get_slots, search_faq], system_prompt=RULES,
                     checkpointer=InMemorySaver())


def ask(thread: str, text: str) -> str:
    config = {"configurable": {"thread_id": thread}}
    return agent.invoke({"messages": [("user", text)]}, config)["messages"][-1].text

# ## Two customers, two threads

for thread, text in (("customer-a", "Hi, I'm Ravi. What are your cancellation rules?"),
                     ("customer-b", "What's my name?"),
                     ("customer-b", "I'm Meena. Can I bring my car on Sunday?"),
                     ("customer-a", "What's my name, and what did I ask about?"),
                     ("customer-b", "And what's my name?")):
    print(f"{thread}> {text}\nBot: {ask(thread, text)}\n")

# Expected: customer-b doesn't know a name until Meena introduces herself; customer-a is still Ravi. Each `thread_id` has its own history in the checkpointer. `InMemorySaver` keeps it only while the notebook runs.

# ## Break it: a question the documents don't cover

print(ask("break-it", "Do you offer free pickup and drop of my car from my home?"))

# It should say it will check with the owner, not invent a service. The rule "If the tools don't answer, say I'll check with the owner" is what keeps it honest; without it, the model tends to guess.

# ## Sign-off: all the tests, aim for 80%
#
# The ten Day 3 tests plus five policy tests. Every question runs in a fresh thread.

import csv

day3_tests = Path("../Day-3/tests.csv")
if day3_tests.exists():
    with day3_tests.open(encoding="utf-8", newline="") as file:
        TESTS = list(csv.DictReader(file))
else:
    TESTS = [{"question": q, "must_include": m} for q, m in (
        ("How much is an oil change?", "1500"), ("How much does a car wash cost?", "500"),
        ("What is the price of a basic inspection?", "800"), ("Is the garage open on Sunday?", "Sunday"),
        ("What time does the garage open?", "09:00"), ("Can I book a 2 PM appointment on Monday?", "14:00"),
        ("Who has to approve a booking?", "owner"), ("What should I bring for drop-off?", "reference"),
        ("What car detail should I supply when booking?", "model"),
        ("How do I cancel an approved booking?", "owner"))]
TESTS += [{"question": q, "must_include": m} for q, m in (
    ("Do you work on Sundays?", "closed"),
    ("Who approves my booking?", "owner"),
    ("What happens to my slot if the owner declines my booking?", "open"),
    ("How do I move my appointment to another time?", "reception"),
    ("Can you repaint my whole car?", "owner"),
)]
print(len(TESTS), "tests")

results, passed = [], 0
for number, case in enumerate(TESTS):
    answer = ask(f"signoff-{number}", case["question"])
    ok = case["must_include"].casefold() in answer.casefold()
    passed += ok
    results.append({**case, "passed": ok, "answer": answer})
    print(f"{'PASS' if ok else 'FAIL'} | {case['question']} | {' '.join(answer.split())}")

rate = passed / len(TESTS)
print(f"\nSIGN-OFF PASS RATE: {passed}/{len(TESTS)} = {rate:.0%} "
      f"({'meets' if rate >= 0.8 else 'below'} the 80% target)")
with open("day5_tests.csv", "w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(file, fieldnames=["question", "must_include", "passed", "answer"])
    writer.writeheader()
    writer.writerows(results)

# Read any FAIL answer: a phrase check can fail a correct paraphrase (for example "the slot becomes available" instead of "open").

# ## Before Day 6: the workflow on paper
#
# ```mermaid
# flowchart TD
#     A([Customer message]) --> B{What kind of message?}
#     B -->|question| C[Search facts, prices and times]
#     C --> D[Answer with the policy ID]
#     B -->|booking| E[Extract and check the booking]
#     E --> F{All details valid?}
#     F -->|no| G[Ask for what's missing]
#     F -->|yes| H[Prepare a draft for the owner]
#     B -->|other| I[Explain what the garage can help with]
# ```
