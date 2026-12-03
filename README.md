# Garage Desk · One Person Company AI Agents

An AI front desk for a car garage, built over Days 1–9 of the One Person Company workshop. It answers questions about services, prices and policies, checks appointment times and prepares booking requests. The owner approves or declines each request, and only approved bookings are saved, with an invoice. On Day 8 a supervisor coordinates three roles: Reception, Operations and Marketing. On Day 9 customers reach the team on Telegram, the owner approves with one tap, and each approved booking is copied to a Google Sheet with the invoice emailed to the owner.

**The business:** seven services: an oil change (Rs 1500), a car wash (Rs 500), a basic inspection (Rs 800), a battery check (Rs 300), interior cleaning (Rs 900), wheel alignment (Rs 1200) and a brake service (Rs 1800). Open Monday to Saturday, 09:00–17:00, with appointments at 09:00, 10:00, 11:00, 12:00, 14:00, 15:00 and 16:00 (lunch at 13:00). The lists live in `SERVICES` and `SLOTS` in `tools.py`, and the bot, the web app and the validators all read them from there.

## What's where

| Folder | Day | What it shows | Saved result |
|---|---|---|---|
| [Day-1](Day-1) | First API call | Groq SDK, 5 facts + 3 rules, 3 customer questions, temperature, hallucination, memory and tokens | 3 questions answered correctly |
| [Day-2](Day-2) | Prompts, memory, JSON | Catalogue dict, chat with `MAX_TURNS`, few-shot classifier, `json.loads` in `try/except` | classifier 5/5 |
| [Day-3](Day-3) | LangChain | `prompt \| llm \| parser` with history, `tests.csv`, improve and temperature experiments | tests 10/10 |
| [Day-4](Day-4) | Tools, Pydantic, Sheets | `@tool`s, 5 messy messages → `Booking`, trace, `tool1` experiment, `log_booking` to Google Sheets | 3/5 messages became valid bookings, the sheet row was saved |
| [Day-5](Day-5) | Memory and RAG | Chroma + `search_faq`, checkpointer with two threads, sign-off | sign-off 14/15 (93%) |
| [Day-6](Day-6) | LangGraph | `Literal` classifier, 4 nodes + 1 conditional edge, graph picture, streamed branch tests | 4/4 routes correct |
| [Day-7](Day-7) | Owner approval | VS Code project, Reception → owner approval → Operations or decline | owner tests 4/4 |
| [Day-8](Day-8) | Supervisor | Three roles under a supervisor, invoice, `team.log`, the five owner tests | sign-off 5/5 |
| [Day-9](Day-9) | Capstone: real world | `bot.py` on Telegram with Approve/Decline buttons, Google Sheet copy with a CSV backup, invoice by Gmail | offline bot test 13/13; phone sign-off to run |

Days 1–6 are notebooks, as in the Colab sessions, saved **with their outputs** from a real run. Each folder also has a `.py` copy and a README. Days 7–9 are the VS Code project in this folder, and their scripts run the tests against it.

## Setup (Windows)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Put your Groq key in `.env` as `GROQ_API_KEY`. Without a key, the Day 7–8 project and the web app still run on typed commands.

- **Notebooks in VS Code:** open `Day-N/task.ipynb`, choose the `.venv` interpreter as the kernel and click **Run All**. The key is read from `.env`.
- **Notebooks in Colab:** upload the notebook, add `GROQ_API_KEY` under **Secrets** and run all cells. The first cell installs what Colab is missing.
- **Day 4 Google Sheets:** see [Day-4/README.md](Day-4/README.md).
- **Day 9 Telegram and Gmail:** see [Day-9/README.md](Day-9/README.md), then check your setup with `Day-9/task.py`.

## The app (Days 7–9 project)

| File | What it holds |
|---|---|
| `tools.py` | Services, slots, the `Booking` record, SQLite storage, the shared tools `get_price`, `get_slots`, `search_faq`, and the Day 9 adapters `record_booking` (Sheet + CSV backup) and `send_email` (Gmail) |
| `agents.py` | The three roles: Reception, Marketing, Operations (with the invoice) |
| `team.py` | `TeamState`, the supervisor, owner approval and the graph |
| `bot.py` | Telegram bot (Day 9): `.\.venv\Scripts\python.exe bot.py` |
| `app.py` | Terminal app: `.\.venv\Scripts\python.exe app.py` |
| `ui.py`, `desk.py` | Web app (extra, beyond the course): `.\.venv\Scripts\python.exe -m streamlit run ui.py` |
| `garage_faq.txt` | The 16 garage facts searched by `search_faq` |
| `tests.csv`, `policy_tests.csv` | The customer test questions |

### Web app

The web app runs the same Day 8 team in the browser at http://localhost:8501. The **Customer** view has a chat, a booking form that only offers free times, and the status of each request. The **Owner** view has an approvals queue, the saved bookings, Marketing drafts and the activity log. Set `OWNER_PIN` in `.env` to lock the owner view. Approved bookings are saved in `data/garage.sqlite3`; chats and pending requests clear when the app restarts.

## Secrets

`.gitignore` keeps `.env` (Groq key, bot token, Gmail App Password), `credentials.json`, `.venv/`, `data/` and `*.log` out of Git. Never paste a key into a notebook cell: Colab reads it from Secrets and VS Code reads it from `.env`.
