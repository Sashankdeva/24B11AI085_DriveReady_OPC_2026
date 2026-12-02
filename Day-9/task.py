"""Day 9 setup check: is everything bot.py needs in place?

    ..\\.venv\\Scripts\\python.exe task.py                    # check .env, Telegram, the Sheet, Gmail
    ..\\.venv\\Scripts\\python.exe task.py --send-test-email  # also email a test invoice to OWNER_EMAIL
    ..\\.venv\\Scripts\\python.exe task.py --fallback-demo    # break it: a sheet the robot can't open

The checks only read: they never post to Telegram, add a sheet row or send mail unless you ask.
"""

import argparse
import asyncio
from datetime import date, timedelta
import logging
import os
from pathlib import Path
import smtplib
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(errors="replace")

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")
from tools import SHEET_HEADINGS, Booking, bookings_sheet, record_booking, send_email  # noqa: E402

KEYS = ["GROQ_API_KEY", "TELEGRAM_BOT_TOKEN", "OWNER_CHAT_ID", "GARAGE_SHEET_ID",
        "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "OWNER_EMAIL"]


def show(ok: bool, name: str, detail: str) -> bool:
    print(f"{'OK  ' if ok else 'FIX '} {name:<10} {detail}")
    return ok


def check_env() -> bool:
    missing = [key for key in KEYS if not os.getenv(key)]
    return show(not missing, ".env", "all 7 keys set" if not missing else "missing: " + ", ".join(missing))


def check_telegram() -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        return show(False, "Telegram", "add TELEGRAM_BOT_TOKEN from @BotFather")
    from telegram import Bot

    try:
        me = asyncio.run(Bot(token).get_me())
    except Exception as error:
        return show(False, "Telegram", f"{type(error).__name__}: copy the token again from BotFather")
    owner = os.getenv("OWNER_CHAT_ID", "")
    if not owner.lstrip("-").isdigit() or int(owner) == 0:
        return show(False, "Telegram", f"@{me.username} works; now send it /myid and put the number in OWNER_CHAT_ID")
    return show(True, "Telegram", f"@{me.username}, owner chat id set")


def check_sheet() -> bool:
    if not os.getenv("GARAGE_SHEET_ID"):
        return show(False, "Sheet", "add GARAGE_SHEET_ID (the part of the URL between /d/ and /edit)")
    try:
        sheet = bookings_sheet()
        headings = sheet.row_values(1)
    except Exception as error:
        return show(False, "Sheet", f"{type(error).__name__}: share the sheet with client_email as Editor")
    note = "" if headings[:7] == SHEET_HEADINGS else f"; row 1 should read {', '.join(SHEET_HEADINGS)}"
    return show(True, "Sheet", f"'{sheet.spreadsheet.title}' opens{note}")


def check_gmail() -> bool:
    address = os.getenv("GMAIL_ADDRESS", "")
    password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "")
    if not (address and password):
        return show(False, "Gmail", "add GMAIL_ADDRESS and a 16-letter GMAIL_APP_PASSWORD")
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
            server.login(address, password)  # log in only; nothing is sent
    except smtplib.SMTPAuthenticationError:
        return show(False, "Gmail", "535 not accepted: create a new App Password (2-Step Verification on)")
    except Exception as error:
        return show(False, "Gmail", f"{type(error).__name__}: check your connection")
    return show(True, "Gmail", "App Password accepted (nothing sent)")


def fallback_demo() -> None:
    """Point the adapter at a sheet the robot can't open and watch the booking land in the CSV."""
    print("\nBreak it on purpose: a sheet the service account can't see")
    os.environ["GARAGE_SHEET_ID"] = "not-shared-with-the-robot"
    bookings_sheet.cache_clear()
    logging.basicConfig(level=logging.ERROR, format="team.log would say: %(message)s")
    day = date.today() + timedelta(days=1 if date.today().weekday() != 5 else 2)
    backup = Path(tempfile.mkdtemp()) / "sheet_backup.csv"
    where = record_booking("G-DEMO", Booking(name="Ravi", car="Swift", service="oil change", day=day, slot="09:00"),
                           backup=backup)
    print(f"Saved to: {where}\n{backup.read_text(encoding='utf-8')}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--send-test-email", action="store_true")
    parser.add_argument("--fallback-demo", action="store_true")
    args = parser.parse_args()

    results = [check_env(), check_telegram(), check_sheet(), check_gmail()]
    print(f"\n{sum(results)}/4 ready." + ("" if all(results) else " Fix the lines marked FIX, then run this again."))
    if all(results):
        print("Start the bot from the project folder:  .\\.venv\\Scripts\\python.exe bot.py")
    if args.send_test_email:
        sent = send_email(os.getenv("OWNER_EMAIL", ""), "Garage Desk test invoice",
                          "INVOICE · Garage Desk · G-TEST\nThis is a test from task.py.")
        print("Test email:", "sent to OWNER_EMAIL" if sent else "not sent (see team.log)")
    if args.fallback_demo:
        fallback_demo()


if __name__ == "__main__":
    main()
