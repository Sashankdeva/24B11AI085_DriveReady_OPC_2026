"""Day 9: Garage Desk on Telegram. Customers chat with the bot; the owner approves with one tap.

bot.py is only a new front door, like app.py (terminal) and ui.py (web). It calls the same
Day 8 team from team.py. Run it with:  .\\.venv\\Scripts\\python.exe bot.py
"""

import asyncio
import logging
import os
from uuid import uuid4

from dotenv import load_dotenv
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from app import ROOT, garage_model
import agents
from team import build_team, owner_brief

load_dotenv(ROOT / ".env")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                    handlers=[logging.FileHandler(ROOT / "team.log", encoding="utf-8"), logging.StreamHandler()])
logging.getLogger("httpx").setLevel(logging.WARNING)  # hide Telegram's polling noise

log = logging.getLogger("garage")
_owner = os.getenv("OWNER_CHAT_ID", "").strip()
OWNER_CHAT_ID = int(_owner) if _owner.lstrip("-").isdigit() else 0  # from /myid on the owner's phone; 0 until then
graph = build_team(ROOT / "data" / "garage.sqlite3", garage_model(), connect=True)
pending: dict[str, int] = {}  # reference (= thread id) -> the customer's chat id
HELP = ("Ask about services, prices, times or policies, or book like this:\n"
        "book | name | car model | service | YYYY-MM-DD | HH:MM\n"
        "Services: oil change, car wash, basic inspection. Times: 09:00, 11:00, 14:00.")


def run_team(payload, reference: str) -> dict:
    """The team is ordinary, slow code; the handlers run it in a worker thread."""
    config = {"configurable": {"thread_id": reference}, "recursion_limit": 15}
    return graph.invoke(payload, config)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Hi! I'm the Garage Desk helper.\n" + HELP)


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.info("myid: chat id %s", update.effective_chat.id)
    await update.message.reply_text(f"Your chat id is {update.effective_chat.id}")


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(agents.reception("services", ROOT / "data" / "garage.sqlite3")["reply"])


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
        f"Rs {b['price']}) is with the owner. You'll get the decision here.")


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


def main() -> None:
    if not OWNER_CHAT_ID:
        log.warning("OWNER_CHAT_ID is not set: send /myid from the owner's phone and add it to .env")
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", start))
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CommandHandler("menu", menu))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.add_error_handler(on_error)
    log.info("Garage Desk bot is running. Press Ctrl+C to stop.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
