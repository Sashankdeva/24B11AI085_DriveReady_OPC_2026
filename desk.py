"""The Day 8 team behind the web app: customer chats, owner approvals and saved bookings.

One Desk lives for as long as the app runs, shared by every browser tab, so a customer's
request appears on the owner's page and the owner's decision appears in that customer's chat.
Chats and pending approvals are kept in memory; approved bookings are saved in SQLite.
"""

from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime
import logging
from pathlib import Path
import sqlite3
from threading import Lock
from uuid import uuid4

from langgraph.errors import GraphRecursionError
from langgraph.types import Command

from app import ROOT, garage_model
from team import BookingMemory, build_team, owner_brief
from tools import SLOTS


log = logging.getLogger("garage")


@dataclass
class Request:
    reference: str
    customer: str
    details: dict  # name, car, service, day, slot, price: what the owner sees
    status: str = "pending"  # pending, approved or declined
    created: datetime = field(default_factory=datetime.now)


class Desk:
    def __init__(self, database: Path = ROOT / "data" / "garage.sqlite3", model="auto", connect: bool = True):
        self.database = database
        self.model = garage_model() if model == "auto" else model
        self.graph = build_team(database, self.model, connect)
        self.chats: dict[str, list[dict]] = {}
        self.requests: dict[str, Request] = {}
        self.memory = BookingMemory()  # an unfinished booking per customer, completed by the next message
        self.lock = Lock()

    @property
    def online(self) -> bool:
        return self.model is not None

    # ---------------------------------------------------------------- customer side

    def chat(self, customer: str) -> list[dict]:
        with self.lock:
            return list(self.chats.get(customer, []))

    def _say(self, customer: str, role: str, text: str) -> None:
        with self.lock:
            self.chats.setdefault(customer, []).append({"role": role, "text": text})

    def send(self, customer: str, text: str, shown: str | None = None) -> None:
        """Run one customer message through the supervisor and record the reply.
        `shown` is what the chat displays instead of the raw text (used by the booking form)."""
        text = text.strip()
        if not text:
            return
        self._say(customer, "user", shown or text)
        if owner_brief(text) is not None:
            self._say(customer, "assistant", "Owner requests go through the owner desk, not the customer chat.")
            return
        if shown is None:  # typed in the chat, not sent by the booking form
            text = self.memory.combine(customer, text)
        reference = f"G-{uuid4().hex[:8].upper()}"
        config = {"configurable": {"thread_id": reference}, "recursion_limit": 15}
        try:
            result = self.graph.invoke({"message": text, "reference": reference}, config)
        except GraphRecursionError:
            self._say(customer, "assistant", "That took too many steps. Please try again.")
            return
        except Exception as error:
            log.warning("Customer request %s failed with %s", reference, type(error).__name__)
            self._say(customer, "assistant", "Sorry, something went wrong. Please try again in a moment.")
            return
        self.memory.update(customer, text, result)
        if result.get("__interrupt__"):
            details = result["__interrupt__"][0].value
            with self.lock:
                self.requests[reference] = Request(reference, customer, details)
            self._say(customer, "assistant",
                      f"Thanks, {details['name']}! Request {reference} ({details['service']}, "
                      f"{details['day']} at {details['slot']}, Rs {details['price']}) is with the owner. "
                      "You'll see the decision here." + (f" {result['note']}" if result.get("note") else ""))
        else:
            self._say(customer, "assistant", result.get("reply", "Sorry, I couldn't handle that."))

    def book(self, customer: str, name: str, car: str, service: str, day: date, slot: str) -> None:
        """The booking form sends the same typed command the terminal uses."""
        name, car = (" ".join(value.replace("|", " ").split()) for value in (name, car))
        self.send(customer, f"book | {name} | {car} | {service} | {day.isoformat()} | {slot}",
                  shown=f"Booking request: {service} for my {car} on {day:%a %d %b} at {slot}. I'm {name}.")

    def customer_requests(self, customer: str) -> list[Request]:
        with self.lock:
            return [request for request in self.requests.values() if request.customer == customer]

    # ---------------------------------------------------------------- owner side

    def pending(self) -> list[Request]:
        with self.lock:
            return sorted((r for r in self.requests.values() if r.status == "pending"), key=lambda r: r.created)

    def decided(self) -> list[Request]:
        with self.lock:
            return sorted((r for r in self.requests.values() if r.status != "pending"),
                          key=lambda r: r.created, reverse=True)

    def decide(self, reference: str, approved: bool) -> str:
        """Resume the paused graph with the owner's answer; Operations saves only on yes."""
        with self.lock:
            request = self.requests.get(reference)
            if request is None or request.status != "pending":
                return "This request was already handled."
            request.status = "deciding"
        config = {"configurable": {"thread_id": reference}, "recursion_limit": 15}
        try:
            result = self.graph.invoke(Command(resume=approved), config)
        except Exception as error:
            log.warning("Decision on %s failed with %s", reference, type(error).__name__)
            with self.lock:
                request.status = "pending"
            return "Something went wrong. The request is still pending."
        reply = result.get("reply", "")
        saved = approved and "invoice" in result
        with self.lock:
            request.status = "approved" if saved else "slot taken" if approved else "declined"
        self._say(request.customer, "assistant", reply)
        return reply

    def draft_post(self, brief: str) -> str:
        brief = brief.strip()
        if not brief:
            return "Write a brief first, for example: a weekend car wash post."
        reference = f"M-{uuid4().hex[:8].upper()}"
        config = {"configurable": {"thread_id": reference}, "recursion_limit": 15}
        try:
            return self.graph.invoke({"message": "Owner: " + brief, "reference": reference}, config)["reply"]
        except Exception as error:
            log.warning("Marketing draft failed with %s", type(error).__name__)
            return "Sorry, the draft failed. Please try again."

    # ---------------------------------------------------------------- saved bookings

    def bookings(self) -> list[dict]:
        if not self.database.is_file():
            return []
        with closing(sqlite3.connect(self.database)) as connection:
            connection.row_factory = sqlite3.Row
            try:
                rows = connection.execute("SELECT * FROM bookings ORDER BY day, slot").fetchall()
            except sqlite3.OperationalError:
                return []
        return [dict(row) for row in rows]

    def open_slots(self, day: date) -> list[str]:
        """Offered times on a day that are not booked yet and not already past."""
        if day.weekday() == 6 or day < date.today():
            return []
        taken = {row["slot"] for row in self.bookings() if row["day"] == day.isoformat()}
        now = datetime.now()
        return [slot for slot in SLOTS if slot not in taken
                and (day > now.date() or slot > now.strftime("%H:%M"))]
