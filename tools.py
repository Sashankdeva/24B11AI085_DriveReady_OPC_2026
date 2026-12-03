from contextlib import closing
import csv
from datetime import date, datetime, time
from email.message import EmailMessage
from functools import lru_cache
import logging
import os
from pathlib import Path
import smtplib
import sqlite3

from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, field_validator


ROOT = Path(__file__).resolve().parent
log = logging.getLogger("garage")
SERVICES = {
    "oil change": 1500,
    "car wash": 500,
    "basic inspection": 800,
    "battery check": 300,
    "interior cleaning": 900,
    "wheel alignment": 1200,
    "brake service": 1800,
}
SLOTS = ("09:00", "10:00", "11:00", "12:00", "14:00", "15:00", "16:00")  # 13:00 is the lunch break
FAQS = {
    "hours": "Garage Desk is open Monday to Saturday, 09:00 to 17:00, and closed on Sundays.",
    "cancellation": "To cancel an approved booking, contact the garage owner.",
    "drop-off": "Bring your car and booking reference to reception at your confirmed time.",
}


class Booking(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str
    car: str
    service: str
    day: date
    slot: time

    @field_validator("name", "car")
    @classmethod
    def required_text(cls, value: str) -> str:
        if not value or len(value) > 80:
            raise ValueError("Enter between 1 and 80 characters.")
        return value

    @field_validator("service")
    @classmethod
    def menu_service(cls, value: str) -> str:
        service = value.lower()
        if service not in SERVICES:
            raise ValueError(f"Choose one of: {', '.join(SERVICES)}.")
        return service

    @property
    def slot_label(self) -> str:
        return self.slot.strftime("%H:%M")


def booking_issue(booking: Booking) -> str | None:
    now = datetime.now()
    if booking.day < now.date() or booking.day.weekday() == 6:
        return "Choose today or a future date from Monday to Saturday."
    if booking.slot.isoformat(timespec="minutes") not in SLOTS or booking.slot.second or booking.slot.microsecond:
        return f"Choose one of these slots: {', '.join(SLOTS)}."
    if booking.day == now.date() and booking.slot <= now.time():
        return "That time has passed. Choose a later slot or a future date."
    return None


def slot_taken(database: Path, booking: Booking) -> bool:
    if not database.is_file():
        return False
    with closing(sqlite3.connect(database)) as connection:
        table_exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'bookings'"
        ).fetchone()
        if not table_exists:
            return False
        return connection.execute(
            "SELECT 1 FROM bookings WHERE day = ? AND slot = ?",
            (booking.day.isoformat(), booking.slot_label),
        ).fetchone() is not None


def free_slots(database: Path, day: date) -> list[str]:
    """Offered times on a day that are still free: not booked, not past, and never on a Sunday."""
    now = datetime.now()
    if day < now.date() or day.weekday() == 6:
        return []
    taken: set[str] = set()
    if database.is_file():
        with closing(sqlite3.connect(database)) as connection:
            try:
                taken = {row[0] for row in connection.execute(
                    "SELECT slot FROM bookings WHERE day = ?", (day.isoformat(),))}
            except sqlite3.OperationalError:  # no bookings table yet
                pass
    return [slot for slot in SLOTS if slot not in taken
            and (day > now.date() or time.fromisoformat(slot) > now.time())]


def save_booking(database: Path, reference: str, booking: Booking) -> bool:
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS bookings (
                reference TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                car TEXT NOT NULL,
                service TEXT NOT NULL,
                day TEXT NOT NULL,
                slot TEXT NOT NULL,
                price INTEGER NOT NULL,
                UNIQUE (day, slot)
            )
        """)
        result = connection.execute("""
            INSERT INTO bookings VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
        """, (reference, booking.name, booking.car, booking.service,
              booking.day.isoformat(), booking.slot_label, SERVICES[booking.service]))
        if result.rowcount == 1:
            return True
        # A resumed run that already saved this same reference is successful.
        return connection.execute(
            "SELECT 1 FROM bookings WHERE reference = ?", (reference,)
        ).fetchone() is not None


# Shared tools. Days 4-5 give them to the exercise agents; Day 8 gives them to Reception.

@tool
def get_price(service: str) -> str:
    """Look up the fixed price in rupees for one garage service.

    Args:
        service: "oil change", "car wash", "basic inspection", "battery check",
            "interior cleaning", "wheel alignment" or "brake service"
    """
    name = service.strip().casefold()
    if name not in SERVICES:
        return f"'{service}' is not on the service list. We offer: {', '.join(SERVICES)}."
    return f"{name}: Rs {SERVICES[name]}"


@tool
def get_slots(day: date) -> str:
    """List the appointment times the garage offers on a date (YYYY-MM-DD).
    The owner still approves each booking, and a time can be taken before then."""
    now = datetime.now()
    if day < now.date():
        return f"{day} has already passed."
    if day.weekday() == 6:
        return f"The garage is closed on Sundays ({day})."
    times = [slot for slot in SLOTS if day > now.date() or time.fromisoformat(slot) > now.time()]
    return f"Times offered on {day}: {', '.join(times)}." if times else f"No times are left on {day}."


def load_faq(path: Path = ROOT / "garage_faq.txt") -> dict[str, str]:
    """Read garage_faq.txt, one 'id | fact' per line."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(tuple(part.strip() for part in line.split("|", 1)) for line in lines if "|" in line)


@lru_cache(maxsize=1)
def faq_collection():
    """Index each fact as one Chroma document, saved on disk in data/chroma."""
    import chromadb

    facts = load_faq()
    client = chromadb.PersistentClient(path=str(ROOT / "data" / "chroma"))
    collection = client.get_or_create_collection("garage_faq", configuration={"hnsw": {"space": "cosine"}})
    stale = set(collection.get()["ids"]) - set(facts)
    if stale:
        collection.delete(ids=sorted(stale))
    collection.upsert(ids=list(facts), documents=list(facts.values()))
    return collection


def find_policies(question: str, limit: int = 3, max_distance: float = 0.7) -> list[str]:
    """Return up to `limit` close facts as '[id] text' strings."""
    found = faq_collection().query(query_texts=[question], n_results=limit, include=["documents", "distances"])
    return [f"[{key}] {text}" for key, text, distance in
            zip(found["ids"][0], found["documents"][0], found["distances"][0]) if distance < max_distance]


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
    passages = find_policies(question)
    return "\n".join(passages) if passages else "No matching policy. Say you'll check with the owner."


# Day 9 adapters: the outside world. Operations calls them after saving; the agents never change.

SHEET_HEADINGS = ["reference", "name", "car", "service", "day", "slot", "price"]


@lru_cache(maxsize=1)
def bookings_sheet():
    """Sign in as the service account (credentials.json) and open the owner's sheet."""
    import gspread

    key_file = ROOT / os.getenv("GARAGE_GOOGLE_CREDENTIALS", "credentials.json")
    return gspread.service_account(filename=str(key_file)).open_by_key(os.environ["GARAGE_SHEET_ID"]).sheet1


def record_booking(reference: str, booking: Booking, backup: Path = ROOT / "data" / "sheet_backup.csv") -> str:
    """Copy an approved booking into the Google Sheet. SQLite already holds it; if Sheets
    fails, the row goes to a CSV backup and the error to team.log, so no booking is lost."""
    row = [reference, booking.name, booking.car, booking.service, booking.day.isoformat(),
           booking.slot_label, SERVICES[booking.service]]
    if not os.getenv("GARAGE_SHEET_ID"):
        log.warning("sheets: GARAGE_SHEET_ID not set; %s saved to %s instead", reference, backup.name)
    else:
        try:
            bookings_sheet().append_row(row, value_input_option="RAW")
            log.info("sheets: row added for %s", reference)
            return "sheet"
        except Exception:
            log.exception("Sheets failed for %s; saved to %s instead", reference, backup.name)
    backup.parent.mkdir(parents=True, exist_ok=True)
    new_file = not backup.is_file()
    with backup.open("a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if new_file:
            writer.writerow(SHEET_HEADINGS)
        writer.writerow(row)
    return "csv backup"


def send_email(to: str, subject: str, body: str) -> bool:
    """Send one email from the garage's Gmail with an App Password. A failure is logged and
    never stops the team: the booking is already saved."""
    address = os.getenv("GMAIL_ADDRESS", "")
    password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "")  # Google shows it in groups of 4
    if not (to and address and password):
        log.info("gmail: not set up, skipped '%s'", subject)
        return False
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = address, to, subject
    message.set_content(body)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
            server.login(address, password)
            server.send_message(message)
        log.info("gmail: sent '%s'", subject)
        return True
    except Exception:
        log.exception("Email failed: '%s'", subject)
        return False
