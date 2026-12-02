"""Garage Desk web app. Run: .venv\\Scripts\\python.exe -m streamlit run ui.py"""

from datetime import date, timedelta
import hmac
import logging
import os
from uuid import uuid4

import streamlit as st

from app import ROOT
from desk import Desk
from tools import SERVICES, SLOTS


LOG_FILE = ROOT / "team.log"
STATUS = {"pending": "🟡 Waiting for owner", "deciding": "🟡 Owner deciding", "approved": "🟢 Confirmed",
          "declined": "🔴 Declined", "slot taken": "🔴 Slot taken"}

st.set_page_config(page_title="Garage Desk", page_icon="🔧", layout="wide")


@st.cache_resource
def get_desk() -> Desk:
    """One Desk for the whole app, shared by every browser tab."""
    garage = logging.getLogger("garage")
    if not any(isinstance(handler, logging.FileHandler) for handler in garage.handlers):
        handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(message)s"))
        garage.addHandler(handler)
        garage.setLevel(logging.INFO)
    return Desk()


def next_open_day() -> date:
    day = date.today() + timedelta(days=1)
    return day + timedelta(days=1) if day.weekday() == 6 else day


# ---------------------------------------------------------------- customer

@st.fragment(run_every="3s")
def chat_history(desk: Desk, customer: str) -> None:
    box = st.container(height=430, border=True)
    messages = desk.chat(customer)
    if not messages:
        box.chat_message("assistant", avatar="🔧").write(
            "Hi! I'm the Garage Desk front desk. Ask me about prices, opening hours or our policies, "
            "or book a service with the form on the right.")
    for message in messages:
        box.chat_message(message["role"], avatar="🔧" if message["role"] == "assistant" else "🙂").write(
            message["text"].replace("\n", "  \n"))  # keep the invoice's line breaks in Markdown


@st.fragment(run_every="3s")
def my_requests(desk: Desk, customer: str) -> None:
    requests = desk.customer_requests(customer)
    if not requests:
        st.caption("No booking requests yet.")
    for request in reversed(requests):
        d = request.details
        st.markdown(f"**{request.reference}** · {d['service'].title()} · {d['day']} {d['slot']}  \n"
                    f"{STATUS.get(request.status, request.status)}")


def customer_page(desk: Desk) -> None:
    customer = st.session_state.setdefault("customer", uuid4().hex)
    st.title("🔧 Garage Desk")
    st.caption("Car servicing made simple: ask a question, or request a slot and the owner confirms it.")
    chat_col, book_col = st.columns([3, 2], gap="large")

    with chat_col:
        st.subheader("Chat with us")
        chat_history(desk, customer)
        if text := st.chat_input("Ask about prices, hours or booking…"):
            with st.spinner("The front desk is replying…"):
                desk.send(customer, text)
            st.rerun()
        if not desk.online:
            st.caption("Offline mode: try `services`, `faq` or the booking form.")

    with book_col:
        st.subheader("Book a service")
        day = st.date_input("Date", value=next_open_day(), min_value=date.today(),
                            max_value=date.today() + timedelta(days=30), format="DD/MM/YYYY")
        slots = desk.open_slots(day)
        if day.weekday() == 6:
            st.warning("We're closed on Sundays. Please pick Monday to Saturday.")
        elif not slots:
            st.warning("No times left on this day. Please pick another date.")
        with st.form("booking", border=True):
            name = st.text_input("Your name", max_chars=80)
            car = st.text_input("Car model", max_chars=80, placeholder="e.g. Swift")
            service = st.selectbox("Service", list(SERVICES),
                                   format_func=lambda s: f"{s.title()} · Rs {SERVICES[s]}")
            slot = st.selectbox("Time", slots, disabled=not slots, placeholder="No times available")
            sent = st.form_submit_button("Request booking", type="primary", width="stretch",
                                         disabled=not slots)
        if sent:
            if not name.strip() or not car.strip():
                st.error("Please enter your name and car model.")
            else:
                with st.spinner("Checking the slot…"):
                    desk.book(customer, name, car, service, day, slot)
                st.toast("Request sent to the owner for approval.", icon="📨")
                st.rerun()

        st.subheader("My requests")
        my_requests(desk, customer)


# ---------------------------------------------------------------- owner

def owner_unlocked() -> bool:
    pin = os.getenv("OWNER_PIN", "")
    if not pin:
        st.warning("Anyone who opens this page can approve bookings. Set OWNER_PIN in .env to lock it.",
                   icon="🔓")
        return True
    if st.session_state.get("owner_ok"):
        return True
    entered = st.text_input("Owner PIN", type="password")
    if entered and hmac.compare_digest(entered.encode(), pin.encode()):
        st.session_state.owner_ok = True
        st.rerun()
    elif entered:
        st.error("Wrong PIN.")
    return False


@st.fragment(run_every="3s")
def approvals(desk: Desk) -> None:
    pending = desk.pending()
    if not pending:
        st.info("No requests waiting. New booking requests appear here automatically.", icon="✅")
    for request in pending:
        d = request.details
        with st.container(border=True):
            info, yes, no = st.columns([4, 1, 1], vertical_alignment="center")
            info.markdown(f"**{d['name']}** · {d['car']} · **{d['service'].title()}**  \n"
                          f"{d['day']} at {d['slot']} · Rs {d['price']} · `{request.reference}`")
            if yes.button("Approve", key="yes" + request.reference, type="primary", width="stretch"):
                st.toast(desk.decide(request.reference, True))
                st.rerun()  # full rerun so counts and the Bookings tab update
            if no.button("Decline", key="no" + request.reference, width="stretch"):
                desk.decide(request.reference, False)
                st.toast(f"Declined {request.reference}.")
                st.rerun()  # full rerun so counts and the Bookings tab update
    decided = desk.decided()
    if decided:
        st.markdown("**Recent decisions**")
        for request in decided[:8]:
            d = request.details
            st.caption(f"{STATUS.get(request.status, request.status)} · {request.reference} · {d['name']} · "
                       f"{d['service']} · {d['day']} {d['slot']}")


def owner_page(desk: Desk) -> None:
    st.title("🧰 Owner desk")
    if not owner_unlocked():
        return
    waiting = len(desk.pending())
    tabs = st.tabs([f"Approvals ({waiting})", "Bookings", "Marketing", "Activity log"])

    with tabs[0]:
        approvals(desk)

    with tabs[1]:
        rows = desk.bookings()
        today = [row for row in rows if row["day"] == date.today().isoformat()]
        upcoming = [row for row in rows if row["day"] >= date.today().isoformat()]
        a, b, c = st.columns(3)
        a.metric("Today", len(today))
        b.metric("Upcoming", len(upcoming))
        c.metric("Upcoming value", f"Rs {sum(row['price'] for row in upcoming):,}")
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch",
                         column_order=["day", "slot", "name", "car", "service", "price", "reference"])
        else:
            st.caption("No confirmed bookings yet.")

    with tabs[2]:
        st.caption("Marketing drafts posts for you to review. Nothing is published automatically.")
        brief = st.text_area("Brief", placeholder="e.g. Diwali offer: 10% off oil changes this week")
        if st.button("Draft post", type="primary"):
            with st.spinner("Drafting…"):
                st.session_state.draft = desk.draft_post(brief).removeprefix("Draft for owner review: ")
        if st.session_state.get("draft"):
            st.code(st.session_state.draft, language=None, wrap_lines=True)

    with tabs[3]:
        st.caption("The supervisor's routing choices and the owner's decisions, newest last.")
        lines = LOG_FILE.read_text(encoding="utf-8").splitlines()[-40:] if LOG_FILE.is_file() else []
        st.code("\n".join(lines) or "Nothing logged yet.", language=None)


# ---------------------------------------------------------------- page

desk = get_desk()
with st.sidebar:
    st.header("🔧 Garage Desk")
    view = st.radio("View", ["Customer", "Owner"], horizontal=True)
    if desk.online:
        st.success("AI front desk online", icon="🟢")
    else:
        st.warning("Offline: add GROQ_API_KEY to .env for the AI front desk.", icon="🟠")
    st.metric("Waiting for owner", len(desk.pending()))
    st.markdown("**Services**  \n" + "  \n".join(f"{s.title()} · Rs {p}" for s, p in SERVICES.items()))
    st.markdown(f"**Open** Monday to Saturday, 09:00–17:00  \n**Appointment times** {', '.join(SLOTS)}")
    if view == "Customer" and st.button("New chat", width="stretch"):
        st.session_state.customer = uuid4().hex
        st.rerun()

if view == "Customer":
    customer_page(desk)
else:
    owner_page(desk)
