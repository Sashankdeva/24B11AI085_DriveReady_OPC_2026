r"""Day-4 · Tools, structured output and Google Sheets

Generated from the notebook next to this file. Run from this folder:
    ..\.venv\Scripts\python.exe task.py
"""


# # Day 4 · Garage Desk: tools, structured output and Google Sheets
#
# **Today:** the two Day 3 functions become `@tool`s the agent calls by itself. A Pydantic record turns messy customer messages into clean bookings, and a `log_booking` tool saves a booking to Google Sheets for the owner.
#
# **Sheets setup.** In Colab, the cell below asks you to authorise your Google account; set `SHEET_ID` to your sheet. In VS Code, put a service-account `credentials.json` in the project folder, share the sheet with its `client_email` as Editor, and set `GARAGE_SHEET_ID` in `.env`. Without a sheet, `log_booking` only previews the row.

import os
import sys

IN_COLAB = "google.colab" in sys.modules
if IN_COLAB:  # Colab: install the SDK and read the key from Secrets
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "langchain", "langchain-groq", "gspread"], check=True)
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

# ## The two functions, now tools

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

print(get_price.invoke({"service": "oil change"}))
print(get_slots.invoke({"day": demo_day().isoformat()}))
next_sunday = date.today() + timedelta(days=(6 - date.today().weekday()) % 7 or 7)
print(get_slots.invoke({"day": next_sunday.isoformat()}))

# ## The record: a Pydantic `Booking`
#
# `BookingRequest` is what the model fills in from a message: anything may be missing. `Booking` is the strict record that's allowed into the sheet.

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator


class BookingRequest(BaseModel):
    intent: Literal["booking", "question", "other"]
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
    name: str = Field(min_length=1, max_length=80)
    car: str = Field(min_length=1, max_length=80)
    service: str
    day: date
    slot: str

    @field_validator("service")
    @classmethod
    def on_the_menu(cls, value: str) -> str:
        if value.casefold() not in SERVICES:
            raise ValueError(f"choose one of: {', '.join(SERVICES)}")
        return value.casefold()

    @field_validator("day")
    @classmethod
    def open_day(cls, value: date) -> date:
        if value < date.today() or value.weekday() == 6:
            raise ValueError("choose today or a future date from Monday to Saturday")
        return value

    @field_validator("slot")
    @classmethod
    def offered_time(cls, value: str) -> str:
        if value not in SLOTS:
            raise ValueError(f"choose one of: {', '.join(SLOTS)}")
        return value

# ## `with_structured_output` on 5 messy messages

MESSY_MESSAGES = [
    "hi this is Ravi, my swift needs an oil chnage tmrw 9am pls",
    "car wash for the i20 on saturday at 11, name's Meena",
    "how much is a basic inspection??",
    "Arjun here - book an inspection for my Creta next monday, 2 in the afternoon",
    "can u do my car at 4pm",
]
extractor = llm.with_structured_output(BookingRequest)
prompt = (f"Extract a garage request. Today is {date.today():%A %Y-%m-%d}. Resolve relative dates to "
          f"YYYY-MM-DD and times to HH:MM. Services: {', '.join(SERVICES)}. Leave missing values null.")

for number, message in enumerate(MESSY_MESSAGES, 1):
    request = extractor.invoke([("system", prompt), ("human", message)])
    print(f"{number}. {message}\n   {request.model_dump(exclude_none=True)}")
    if request.intent != "booking":
        print(f"   -> {request.intent}, not a booking\n")
        continue
    missing = [field for field, value in request.model_dump(exclude={"intent"}).items() if not value]
    if missing:
        print("   -> incomplete, ask the customer for:", ", ".join(missing), "\n")
        continue
    try:
        print(f"   -> valid Booking: {Booking.model_validate(request.model_dump()).model_dump_json()}\n")
    except ValidationError as error:
        print("   -> not a booking yet:", "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in error.errors()), "\n")

# ## The agent picks its tools
#
# Read the trace: count the model calls and the tool calls for one question.

from langchain.agents import create_agent

AGENT_PROMPT = (f"You are the Garage Desk front desk. Today is {date.today():%A %Y-%m-%d}. Use the tools; "
                "never guess prices or times. You cannot approve or confirm bookings: logging a booking "
                "only sends it to the owner, who decides later. Never say a booking is or will be confirmed or approved; say the owner will review it.")
agent = create_agent(llm, tools=[get_price, get_slots], system_prompt=AGENT_PROMPT)
result = agent.invoke({"messages": [("user", f"What does a car wash cost, and which times are free on {demo_day()}?")]})
for message in result["messages"]:
    message.pretty_print()
model_calls = sum(m.type == "ai" for m in result["messages"])
tool_calls = sum(len(getattr(m, "tool_calls", []) or []) for m in result["messages"])
print(f"\nModel calls: {model_calls}, tool calls: {tool_calls}")

# ## Break it: a tool called `tool1` that "does stuff"

@tool
def tool1(day: date) -> str:
    """does stuff"""
    return get_slots.invoke({"day": day.isoformat()})


vague = create_agent(llm, tools=[get_price, tool1], system_prompt=AGENT_PROMPT)
result = vague.invoke({"messages": [("user", f"Which times are free on {demo_day()}?")]})
used = [call["name"] for m in result["messages"] for call in (getattr(m, "tool_calls", []) or [])]
print("Tools called:", used or "none")
print("Answer:", result["messages"][-1].text)

# With a meaningless name and docstring, the model has to guess what the tool is for. It may skip the tool and answer from nothing, or call it by luck. A clear name and docstring are what let the agent choose correctly.

# ## Google Sheets and the `log_booking` tool
#
# Each name, date and time has one row, so saving the same booking again updates that row; it never adds a duplicate.

from pathlib import Path

SHEET_ID = os.getenv("GARAGE_SHEET_ID", "")  # in Colab, paste your sheet's ID here
worksheet = None
try:
    import gspread

    if IN_COLAB:
        from google.colab import auth
        import google.auth

        auth.authenticate_user()
        credentials, _ = google.auth.default()
        worksheet = gspread.authorize(credentials).open_by_key(SHEET_ID).sheet1
    else:
        from dotenv import find_dotenv

        key_file = Path(find_dotenv(usecwd=True)).parent / os.getenv("GARAGE_GOOGLE_CREDENTIALS", "credentials.json")
        if SHEET_ID and key_file.is_file():
            worksheet = gspread.service_account(filename=str(key_file)).open_by_key(SHEET_ID).sheet1
except Exception as error:
    print(f"Sheets not connected ({type(error).__name__}); log_booking will preview rows only.")
print("Connected to:", f"{worksheet.spreadsheet.title} / {worksheet.title}" if worksheet else "preview only")

@tool
def log_booking(name: str, car: str, service: str, day: str, slot: str) -> str:
    """Record one complete booking request in the garage's Google Sheet for the owner to review.
    Use it only when the customer gives name, car model, service, date (YYYY-MM-DD) and time (HH:MM).
    Logging is not a confirmation: the owner still approves the booking."""
    try:
        booking = Booking(name=name, car=car, service=service, day=day, slot=slot)
    except ValidationError as error:
        return "Not logged: " + "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in error.errors())
    row = ["DAY 4", booking.name, booking.car, booking.service, booking.day.isoformat(), booking.slot,
           SERVICES[booking.service]]
    if worksheet is None:
        return f"Preview only (no sheet connected): {row}"
    for number, existing in enumerate(worksheet.get_all_values(), 1):
        if existing[1:2] == [booking.name] and existing[4:6] == [row[4], row[5]]:
            worksheet.update(range_name=f"A{number}:G{number}", values=[row])
            return f"Updated row {number} for owner review: {row}"
    worksheet.append_row(row, value_input_option="RAW")
    return f"Logged for owner review: {row}"


booker = create_agent(llm, tools=[get_price, get_slots, log_booking], system_prompt=AGENT_PROMPT)
message = (f"Hi, I'm Asha Demo. What does an oil change cost, which times are free on {demo_day()}, "
           "and please log my Swift for the 09:00 slot.")
result = booker.invoke({"messages": [("user", message)]})
for m in result["messages"]:
    if m.type == "tool":
        print(f"{m.name} -> {m.text}")
print("\nAgent:", result["messages"][-1].text)

# ## Before Day 5: the garage's facts
#
# 15 facts, one per line, saved to `garage_facts.txt`. Tomorrow the agent searches them (RAG) instead of carrying them all in its prompt.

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

Path("garage_facts.txt").write_text("\n".join(f"{key} | {text}" for key, text in FACTS.items()) + "\n",
                                    encoding="utf-8")
print(len(FACTS), "facts written to garage_facts.txt")
