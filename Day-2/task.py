r"""Day-2 · Prompts, memory and JSON

Generated from the notebook next to this file. Run from this folder:
    ..\.venv\Scripts\python.exe task.py
"""


# # Day 2 · Garage Desk: prompts, memory and the Python agents need
#
# **Today:** the garage's catalogue as a Python dict, a function with a docstring, a system prompt in parts (role, facts, rules, menu) and a chatbot that remembers the last `MAX_TURNS` exchanges. Then a few-shot classifier, JSON output, and what happens when memory is too short.

import os
import sys

IN_COLAB = "google.colab" in sys.modules
if IN_COLAB:  # Colab: install the SDK and read the key from Secrets
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "groq"], check=True)
    from google.colab import userdata
    os.environ["GROQ_API_KEY"] = userdata.get("GROQ_API_KEY")
else:  # VS Code / terminal: read the project's .env (never printed, never committed)
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
assert os.getenv("GROQ_API_KEY"), "Add GROQ_API_KEY to Colab Secrets or to the project's .env"
MODEL = "openai/gpt-oss-120b"

from datetime import date, timedelta

from groq import Groq

client = Groq(max_retries=6)

SERVICES = {"oil change": 1500, "car wash": 500, "basic inspection": 800}  # the catalogue, in rupees
SLOTS = ("09:00", "11:00", "14:00")


def quote(service: str) -> str:
    """Return the price line for one service, or say that the garage doesn't list it."""
    price = SERVICES.get(service.strip().casefold())
    if price is None:
        return f"{service} is not on our list. We offer {', '.join(SERVICES)}."
    return f"{service.strip().casefold()}: Rs {price}"


print(quote("Car Wash"), "|", quote("AC repair"))

ROLE = "You are the front desk of Garage Desk, a car garage."
FACTS = [
    "Open Monday to Saturday, 09:00 to 17:00. Closed on Sundays.",
    f"Appointment times are {', '.join(SLOTS)}, with one car per time.",
    "A booking needs the customer's name, car model, service, date and time.",
    "The owner approves every booking. Only an approved booking is confirmed with a reference.",
]
RULES = [
    "Answer only from the facts and menu. If something isn't there, say you'll check with the owner.",
    "Never confirm a booking or promise a finishing time; say the owner confirms bookings.",
    "Quote prices in rupees and reply in under 60 words.",
]


def build_system(rules=RULES) -> str:
    parts = [ROLE, "FACTS:", *[f"- {f}" for f in FACTS], "MENU:", *[f"- {quote(s)}" for s in SERVICES]]
    if rules:
        parts += ["RULES:", *[f"- {r}" for r in rules]]
    return "\n".join(parts)


SYSTEM = build_system()
print(SYSTEM)

# ## A chatbot that remembers
#
# Every call sends the system prompt plus the last `MAX_TURNS` completed exchanges.

MAX_TURNS = 8


def chat_session(max_turns: int = MAX_TURNS, system: str = SYSTEM):
    history: list[tuple[dict, dict]] = []

    def chat(text: str) -> str:
        recent = [message for exchange in history[-max_turns:] for message in exchange]
        messages = [{"role": "system", "content": system}, *recent, {"role": "user", "content": text}]
        reply = client.chat.completions.create(model=MODEL, messages=messages, temperature=0.2)
        answer = reply.choices[0].message.content
        history.append(({"role": "user", "content": text}, {"role": "assistant", "content": answer}))
        return answer

    return chat

# ### Test it like a customer
#
# Say your name, ask for a car wash tomorrow, ask the price for two, then ask what you asked for. It should remember the name and the request, quote Rs 1000, and never promise a time.

chat = chat_session()
for text in ("Hi, I'm Asha. I'd like a car wash for my Swift tomorrow.",
             "What would two car washes cost?",
             "What did I ask for?"):
    print(f"Customer: {text}\nBot: {chat(text)}\n")

# ## Your 10%: try it different ways
#
# **Prompt parts:** delete the RULES and ask for something the garage can't promise. Then put the rules back.

question = "Can you finish my oil change in 10 minutes and confirm 9 am tomorrow?"
for label, system in (("without RULES", build_system(rules=None)), ("with RULES", SYSTEM)):
    print(f"{label}: {chat_session(system=system)(question)}\n")

# **Few-shot:** a classifier with three examples, tested on five new messages.

FEW_SHOT = [
    ("How much is a car wash?", "question"),
    ("Book an oil change for my i20 on Friday at 11, I'm Kiran", "booking"),
    ("Can you recommend a good movie?", "other"),
]
NEW_MESSAGES = [
    ("Are you open on Sunday?", "question"),
    ("I need my Creta inspected tomorrow at 2pm, name Arjun", "booking"),
    ("Put me down for a 9am wash on Monday", "booking"),
    ("What should I bring when I drop off my car?", "question"),
    ("What's the cricket score?", "other"),
]


def classify(message: str) -> str:
    messages = [{"role": "system", "content": "Classify each garage message as booking, question or other. "
                                              "Reply with the label only."}]
    for example, label in FEW_SHOT:
        messages += [{"role": "user", "content": example}, {"role": "assistant", "content": label}]
    reply = client.chat.completions.create(model=MODEL, temperature=0,
                                           messages=messages + [{"role": "user", "content": message}])
    return (reply.choices[0].message.content or "").strip().casefold()


correct = 0
for text, expected in NEW_MESSAGES:
    label = classify(text)
    correct += label == expected
    print(f"{'PASS' if label == expected else 'FAIL'} | {label:<8} (expected {expected}) | {text}")
print(f"Classifier: {correct}/{len(NEW_MESSAGES)}")

# **JSON:** ask for the booking as JSON, then `json.loads` it inside `try/except`, because a model can return broken JSON.

import json


def parse_booking_json(text: str) -> dict | None:
    cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        record = json.loads(cleaned)
    except json.JSONDecodeError as error:
        print(f"Could not parse the JSON ({error.msg}).")
        return None
    return record if isinstance(record, dict) else None


tomorrow = date.today() + timedelta(days=1)
request = f"I'm Asha. Book an oil change for my Swift on {tomorrow} at 9 in the morning."
reply = client.chat.completions.create(model=MODEL, temperature=0, messages=[
    {"role": "system", "content": "Return only a JSON object with keys name, car, service, date (YYYY-MM-DD) "
                                  "and time (HH:MM). Use null for anything missing."},
    {"role": "user", "content": request},
]).choices[0].message.content
print("Model reply:", reply)
record = parse_booking_json(reply or "")
if record:
    print("Parsed:", record, "|", quote(str(record.get("service") or "")))
print("Broken JSON:", parse_booking_json('{"name": "Asha", "car":'))

# **Memory:** with `MAX_TURNS = 2`, say your name, chat for three turns, then ask your name.

short = chat_session(max_turns=2)
for text in ("My name is Ravi.", "Do you wash cars?", "Is an inspection Rs 800?", "Is 11:00 a slot?", "What is my name?"):
    print(f"Customer: {text}\nBot: {short(text)}\n")

# **What happened:** the name was only in the first exchange. With room for two exchanges, it had dropped out of the messages by the last question, so the bot could no longer see it.

# ## Interactive chat
#
# Set `INTERACTIVE = True` to chat yourself. Type `exit` to stop.

INTERACTIVE = False
if INTERACTIVE:
    chat = chat_session()
    while (text := input("you> ").strip()).casefold() != "exit":
        print("Bot:", chat(text))

# ## Before Day 3
#
# The 10 customer questions from Day 1, each with a phrase the answer must include, become `tests.csv` on Day 3. The catalogue dict above becomes the agent's price tool on Day 4.
