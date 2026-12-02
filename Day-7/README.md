# Day 7 · VS Code, hand-offs and owner approval

## Task

Move Garage Desk out of Colab into a real VS Code project. Split the work between two roles, with the owner's yes or no between them, and make sure only an approved booking is ever saved.

## The project (VS Code)

The project root is one folder with its own virtual environment and secrets:

```
Agentic_ai/
├── .venv/              # the project's own libraries (not uploaded)
├── .env                # GROQ_API_KEY and other secrets (not uploaded)
├── .gitignore          # .env, .venv/, credentials.json, data/, *.log
├── requirements.txt
├── tools.py            # services, slots, Booking, SQLite storage, the shared tools
├── agents.py           # Reception, Marketing, Operations
├── team.py             # shared state, owner approval, the Day 8 supervisor
├── app.py              # terminal app
└── data/               # bookings database and the Chroma folder (not uploaded)
```

`.gitignore` was written before the first commit, so `.env` and `credentials.json` never reach GitHub.

## The split

- **Reception** talks to the customer: it answers questions and turns a booking request into a validated draft.
- **Operations** records and acts: after the owner says yes, it saves the booking and returns the invoice.

## The hand-off

The Pydantic `Booking` model in `tools.py` is the only thing that crosses from Reception to Operations: `name`, `car`, `service`, `day` and `slot`. Its validators check that the service is on the menu, that the day is today or later and not a Sunday, and that the time is an offered slot. An invalid request stops at Reception and never reaches the owner.

## The four-node graph

```mermaid
flowchart TD
    Start([Start]) --> R[reception]
    R -->|valid booking| A{owner_approval}
    R -->|question or invalid| Finish([End])
    A -->|yes| O[operations: save + invoice]
    A -->|no| D[decline]
    O --> Finish
    D --> Finish
```

`owner_approval` calls `interrupt()`. The graph pauses and the owner sees a single line: who, which car, which service, when and how much. The graph resumes with the answer.

## Run

```powershell
cd Day-7
..\.venv\Scripts\python.exe task.py          # the owner tests, scripted
..\.venv\Scripts\python.exe task.py --chat   # type requests and approve them yourself
```

The scripted tests use a throwaway database. `--chat` saves to `data/day7.sqlite3`.

## Owner tests

| Test | Expected |
|---|---|
| A valid booking, owner says **yes** | The owner is asked, Operations returns an invoice, and one row is saved |
| Another booking, owner says **no** | The owner is asked and nothing is saved |
| `tyre change` (not on the menu) | Pydantic stops it before the owner is asked |
| Break it: save above `interrupt()` | See below |

Result of the live run: **4/4 passed**.

## Break it on purpose: save above `interrupt()`

The script includes a broken copy of the approval node that saves the booking **before** calling `interrupt()`.

- **Approve once:** the save line runs **twice**. When the graph resumes after `interrupt()`, LangGraph runs the whole node again from the top. With a CSV file that gives two rows; here the database refuses the duplicate reference, so the count stays at 1.
- **Decline:** the row is **saved anyway**, because the save happened before the owner was asked.

A side effect such as saving must come **after** the owner's answer, in its own node (`operations`). That's why the approval node only asks.
