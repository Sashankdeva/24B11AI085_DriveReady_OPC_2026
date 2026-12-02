from datetime import date
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from tools import (Booking, FAQS, SERVICES, SLOTS, booking_issue, get_price, get_slots, record_booking,
                   save_booking, search_faq, send_email, slot_taken)


RECEPTION_PROMPT = (
    "You are Reception at Garage Desk, a car garage. Use get_price for prices, get_slots for the "
    "times on a date and search_faq for policies; never guess. Cite policy IDs such as [hours] "
    "when you use them. If the tools don't answer the question, say you'll check with the owner. "
    "Answer policies in the policy's own words. A weekday name means the next such date from today: "
    "check it with get_slots. Only if no day is given at all, ask which date; don't assume today. "
    "You cannot confirm bookings: to book, the customer gives name, car model, service, date and "
    "time, and the owner approves. Today is {today}. Reply in under 60 words."
)
_reception_agents: dict[int, object] = {}


def reception_agent(model):
    """Build Reception's tool-using agent once per model."""
    if id(model) not in _reception_agents:
        from langchain.agents import create_agent

        _reception_agents[id(model)] = create_agent(
            model, tools=[get_price, get_slots, search_faq],
            system_prompt=RECEPTION_PROMPT.format(today=f"{date.today():%A %Y-%m-%d}"))
    return _reception_agents[id(model)]


class Request(BaseModel):
    intent: Literal["booking", "question", "other"]
    name: str | None = Field(None, description="Customer's name, only if they gave it")
    car: str | None = Field(None, description="Car model, e.g. Swift")
    service: str | None = Field(None, description="oil change, car wash or basic inspection")
    day: str | None = Field(None, description="Date as YYYY-MM-DD, only if the customer gave a day")
    slot: str | None = Field(None, description="Time only, as 24-hour HH:MM, e.g. 14:00; never a date")

    @field_validator("slot")
    @classmethod
    def time_only(cls, value: str | None) -> str | None:
        """Models sometimes return '2026-12-05 11:00' or '9am'; keep a 24-hour HH:MM time."""
        text = (value or "").strip().casefold()
        if match := re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b", text):
            return f"{int(match[1]) % 12 + (12 if match[3] == 'p' else 0):02d}:{match[2] or '00'}"
        times = re.findall(r"\b(\d{1,2}):(\d{2})\b", text)
        return f"{int(times[-1][0]):02d}:{times[-1][1]}" if times else value


def reception(message: str, database: Path, model=None) -> dict:
    lower = message.casefold()
    if lower == "services" or ("price" in lower and any(service in lower for service in SERVICES)):
        menu = ", ".join(f"{service}: Rs {price}" for service, price in SERVICES.items())
        return {"reply": f"Demo service prices: {menu}. Slots: {', '.join(SLOTS)}."}

    command, *parts = [part.strip() for part in message.split("|")]
    if command.casefold() == "book":
        fields = ("name", "car", "service", "day", "slot")
        if len(parts) > len(fields):
            return {"reply": "Use: book | name | car model | service | YYYY-MM-DD | HH:MM"}
        draft = dict(zip(fields, parts))
    elif lower == "faq" or any(topic in lower for topic in FAQS):
        matches = [answer for topic, answer in FAQS.items() if topic in lower]
        return {"reply": " ".join(matches or FAQS.values())}
    elif model is None:
        return {"reply": "Try services, faq, or book | name | car model | service | YYYY-MM-DD | HH:MM."}
    else:
        request = model.with_structured_output(Request).invoke([
            ("system", f"Classify a garage request. Today is {date.today()}. Extract only provided "
                       f"booking details. Resolve relative dates, use YYYY-MM-DD and HH:MM, "
                       f"and leave ambiguous values blank. Known services: {', '.join(SERVICES)}."),
            ("human", message),
        ])
        if request.intent == "question":
            result = reception_agent(model).invoke({"messages": [("user", message)]}, {"recursion_limit": 10})
            return {"reply": result["messages"][-1].text}
        if request.intent == "other":
            return {"reply": "I can help with garage services and appointment requests."}
        draft = request.model_dump(exclude={"intent"})

    missing = [field for field in ("name", "car", "service", "day", "slot") if not draft.get(field)]
    if missing:
        return {"reply": f"Please provide {', '.join(missing)} in a complete booking request."}
    try:
        booking = Booking.model_validate(draft)
    except ValidationError as error:
        issues = [f"{item['loc'][0]}: {item['msg']}" for item in error.errors()]
        return {"reply": "Please check the booking details. " + " ".join(issues)}
    issue = booking_issue(booking)
    if issue:
        return {"reply": issue}
    if slot_taken(database, booking):
        return {"reply": "That slot is already booked. Please choose another slot."}
    return {"booking": booking.model_dump(mode="json")}


def marketing(brief: str, model=None) -> dict:
    if not brief:
        return {"reply": "Enter a brief, for example: Owner: write a weekend car wash post."}
    if model is None:
        for service in SERVICES:
            if service in brief.casefold():
                return {"reply": f"Draft for owner review: Book your next {service} with our garage. "
                                 "Ask garage reception about available appointments."}
        return {"reply": "Draft for owner review: Give your car a fresh start. "
                         "Ask our garage about oil changes, car washes, and basic inspections. "
                         "Contact reception to request a slot."}
    response = model.invoke([
        ("system", "You write short, warm social posts for Garage Desk, a car garage, for the owner to "
                   f"review. Services: {', '.join(SERVICES)}. Always write the draft now, under 40 words, "
                   "ending with an invitation to book with reception. Mention a price or offer only if "
                   "the owner's brief states it; otherwise leave prices out. Never ask questions back "
                   "and never claim the post has been published."),
        ("human", brief),
    ])
    return {"reply": "Draft for owner review: " + response.text}


def operations(database: Path, reference: str, draft: dict, connect: bool = False) -> dict:
    """Save an approved booking and write the invoice. With connect=True (the real apps),
    the Day 9 adapters also copy it to the Google Sheet and email the invoice to the owner."""
    booking = Booking.model_validate(draft)
    if not save_booking(database, reference, booking):
        return {"reply": "The slot was taken before saving. Please choose another slot."}
    invoice = "\n".join([
        f"INVOICE · Garage Desk · {reference}",
        f"{booking.name} · {booking.car}",
        f"{booking.service.title()} · {booking.day:%a %d %b %Y} at {booking.slot_label}",
        f"Total: Rs {SERVICES[booking.service]} (pay at the garage)",
    ])
    if connect:
        record_booking(reference, booking, backup=database.parent / "sheet_backup.csv")
        send_email(os.getenv("OWNER_EMAIL", ""), f"Invoice: {booking.name} · Rs {SERVICES[booking.service]}", invoice)
    return {"invoice": invoice, "reply": f"Booking confirmed, {booking.name}!\n{invoice}"}
