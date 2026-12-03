"""Day 9: Garage Desk on Telegram. Customers chat with the bot; the owner approves with one tap.

bot.py is only a new front door, like app.py (terminal) and ui.py (web). It calls the same
Day 8 team from team.py. Run it with:  .\\.venv\\Scripts\\python.exe bot.py
"""

import asyncio
from datetime import date, timedelta
import logging
import os
from uuid import uuid4

from dotenv import load_dotenv
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonCommands, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from app import ROOT, garage_model
from team import BookingMemory, build_team, owner_brief
from tools import SERVICES, SLOTS, free_slots

load_dotenv(ROOT / ".env")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                    handlers=[logging.FileHandler(ROOT / "team.log", encoding="utf-8"), logging.StreamHandler()])
logging.getLogger("httpx").setLevel(logging.WARNING)  # hide Telegram's polling noise

log = logging.getLogger("garage")
_owner = os.getenv("OWNER_CHAT_ID", "").strip()
OWNER_CHAT_ID = int(_owner) if _owner.lstrip("-").isdigit() else 0  # from /myid on the owner's phone; 0 until then
DATABASE = ROOT / "data" / "garage.sqlite3"
graph = build_team(DATABASE, garage_model(), connect=True)
pending: dict[str, int] = {}  # reference (= thread id) -> the customer's chat id
memory = BookingMemory()  # chat id -> an unfinished booking, so the next message can complete it
HELP = ("Ask me about services, prices, times or policies, or ask to book in your own words.\n\n"
        "/menu - services and prices\n"
        "/times - free times for the next few days (or /times YYYY-MM-DD)\n"
        "/book - how to book\n"
        "/myid - your chat id\n"
        "/help - this message")
COMMANDS = [  # what Telegram lists under the Menu button and when you type "/"
    BotCommand("menu", "Services and prices"),
    BotCommand("times", "Free appointment times"),
    BotCommand("book", "How to book a service"),
    BotCommand("help", "What I can do"),
    BotCommand("myid", "Show your chat id"),
]


def menu_text() -> str:
    lines = [f"- {service.title()}: Rs {price}" for service, price in SERVICES.items()]
    return ("Garage Desk services\n" + "\n".join(lines) +
            f"\n\nOpen Monday to Saturday, 09:00-17:00.\nAppointment times: {', '.join(SLOTS)}.")


def times_text(day: date | None = None) -> str:
    """Free times on one day, or on the next three open days."""
    if day is not None:
        slots = free_slots(DATABASE, day)
        if day.weekday() == 6:
            return f"{day:%a %d %b}: the garage is closed on Sundays."
        return f"{day:%a %d %b}: " + (", ".join(slots) if slots else "no free times (past or fully booked)")
    lines, day = [], date.today()
    while len(lines) < 3:
        slots = free_slots(DATABASE, day)
        if slots:
            lines.append(f"{day:%a %d %b}: {', '.join(slots)}")
        day += timedelta(days=1)
    return "Free times\n" + "\n".join(lines) + "\n\nFor another day: /times YYYY-MM-DD"


def book_text() -> str:
    example_day = date.today() + timedelta(days=1)
    if example_day.weekday() == 6:
        example_day += timedelta(days=1)
    return ("Send your name, car model, service, day and time in one message, for example:\n"
            "I'm Ravi, oil change for my Swift on Friday at 10am\n\n"
            "Or use the exact form:\n"
            f"book | Ravi | Swift | oil change | {example_day} | 10:00\n\n"
            "The owner approves every booking, and you get the invoice here.")


def run_team(payload, reference: str) -> dict:
    """The team is ordinary, slow code; the handlers run it in a worker thread."""
    config = {"configurable": {"thread_id": reference}, "recursion_limit": 15}
    return graph.invoke(payload, config)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.info("telegram: /start or /help")
    memory.forget(update.effective_chat.id)
    await update.message.reply_text("Hi! I'm the Garage Desk helper.\n" + HELP)


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.info("myid: chat id %s", update.effective_chat.id)
    await update.message.reply_text(f"Your chat id is {update.effective_chat.id}")


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.info("telegram: /menu")
    await update.message.reply_text(menu_text())


async def times(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.info("telegram: /times %s", " ".join(context.args or []))
    day = None
    if context.args:
        try:
            day = date.fromisoformat(context.args[0])
        except ValueError:
            await update.message.reply_text("Write the date as YYYY-MM-DD, for example /times 2026-12-05.")
            return
    await update.message.reply_text(times_text(day))


async def book(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.info("telegram: /book")
    await update.message.reply_text(book_text())


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    text = update.message.text.strip()
    brief = owner_brief(text)
    if brief is not None:  # nobody can type their way in: "Owner:" is removed
        text = brief
    is_owner = chat_id == OWNER_CHAT_ID
    if is_owner:  # the owner is known by chat id, never by what is typed
        text = "Owner: " + text
    if not text.strip() or text.strip().casefold() == "owner:":
        await update.message.reply_text(HELP)
        return
    if not is_owner:  # carry an unfinished booking over from the customer's previous message
        text = memory.combine(chat_id, text)
    reference = f"G-{uuid4().hex[:8].upper()}"
    log.info("telegram: new request %s from %s", reference, "owner" if is_owner else "customer")
    try:
        result = await asyncio.to_thread(run_team, {"message": text, "reference": reference}, reference)
    except GraphRecursionError:
        await update.message.reply_text("Sorry, that took longer than expected. The owner will reply personally.")
        return
    except Exception:
        log.exception("team error on %s", reference)
        await update.message.reply_text("Sorry, something went wrong. Please try again in a minute.")
        return
    if not is_owner:
        memory.update(chat_id, text, result)

    if "__interrupt__" not in result:
        await update.message.reply_text(result.get("reply", "Thanks! We'll get back to you."))
        return
    b = result["__interrupt__"][0].value  # name, car, service, day, slot, price
    pending[reference] = chat_id
    buttons = InlineKeyboardMarkup([[InlineKeyboardButton("Approve", callback_data=f"yes|{reference}"),
                                     InlineKeyboardButton("Decline", callback_data=f"no|{reference}")]])
    try:
        await context.bot.send_message(
            OWNER_CHAT_ID,
            f"New booking {reference}: {b['name']} · {b['car']} · {b['service']} · "
            f"{b['day']} at {b['slot']} · Rs {b['price']}",
            reply_markup=buttons)
    except Exception:
        log.exception("could not reach the owner (OWNER_CHAT_ID=%s)", OWNER_CHAT_ID)
    await update.message.reply_text(
        f"Thanks, {b['name']}! Request {reference} ({b['service']}, {b['day']} at {b['slot']}, "
        f"Rs {b['price']}) is with the owner. You'll get the decision here."
        + (f"\n{result['note']}" if result.get("note") else ""))


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()  # always answer a button press
    if query.from_user.id != OWNER_CHAT_ID:  # only the owner can approve
        return
    answer, reference = query.data.split("|")
    customer = pending.pop(reference, None)
    if customer is None:  # tapped twice, or the bot restarted (memory is empty)
        await query.edit_message_text(query.message.text + "\nAlready handled.")
        return
    try:
        result = await asyncio.to_thread(run_team, Command(resume=answer == "yes"), reference)
    except Exception:
        log.exception("decision on %s failed", reference)
        pending[reference] = customer  # keep it waiting so the owner can tap again
        await context.bot.send_message(OWNER_CHAT_ID, f"Something went wrong with {reference}. Tap again.")
        return
    status = "Declined" if answer != "yes" else "Approved" if "invoice" in result else "Slot already taken"
    await query.edit_message_text(f"{query.message.text}\n{status}")
    await context.bot.send_message(customer, result["reply"])


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("telegram error: %s", context.error)


async def register_commands(app: Application) -> None:
    """Tell Telegram the commands, so they appear under the Menu button and when typing "/"."""
    await app.bot.set_my_commands(COMMANDS)
    await app.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    log.info("telegram: %d commands registered", len(COMMANDS))


def main() -> None:
    if not OWNER_CHAT_ID:
        log.warning("OWNER_CHAT_ID is not set: send /myid from the owner's phone and add it to .env")
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).post_init(register_commands).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", start))
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CommandHandler("menu", menu))
    app.add_handler(CommandHandler("times", times))
    app.add_handler(CommandHandler("book", book))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.add_error_handler(on_error)
    log.info("Garage Desk bot is running. Press Ctrl+C to stop.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
