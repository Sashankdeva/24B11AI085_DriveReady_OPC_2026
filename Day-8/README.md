# Day 8 · An AI workforce with a supervisor

## Task

Turn Garage Desk into a team of three roles under one supervisor. Marketing brings customers in, Reception talks to them, and Operations records and confirms. The owner's approval sits between Reception and Operations. Every routing decision and its reason is logged.

## Role cards

| | Reception (sales and support) | Operations | Marketing |
|---|---|---|---|
| **Job** | Answer customers and prepare booking drafts | Save approved bookings and send the invoice | Draft posts and offers for the owner |
| **Tools** | `get_price`, `get_slots`, `search_faq`, booking validation | `save_booking` (SQLite) | None |
| **Reads** | `message` | `booking`, `reference` | `message` (the owner's brief) |
| **Writes** | `reply` or `booking` | `reply`, `invoice` | `reply` |
| **Approval** | Every booking goes to the owner | Runs only after the owner says yes | The owner decides whether to use the draft |
| **Never** | Confirms a booking or invents prices | Saves without approval or double-books a slot | Publishes, or invents prices and offers |

## The contract: `TeamState` in `team.py`

| Key | Who writes | Who reads |
|---|---|---|
| `message` | the terminal or web app | supervisor, Reception, Marketing |
| `reference` | the terminal or web app | Operations |
| `booking` | Reception, and only Reception | owner approval, Operations |
| `approved` | owner approval, and only owner approval | the approval router |
| `reply` | Reception, Marketing, Operations, decline | supervisor, terminal |
| `invoice` | Operations, after saving | terminal, web app |
| `next_role` | supervisor | the router |

## The graph

```mermaid
flowchart TD
    Start([Start]) --> S{supervisor}
    S -->|customer| R[reception]
    S -->|Owner: brief| M[marketing]
    S -->|booking drafted| A{owner_approval}
    S -->|reply ready| Finish([End])
    A -->|yes| O[operations]
    A -->|no| D[decline]
    R --> S
    M --> S
    O --> S
    D --> S
```

Every worker reports back to the supervisor. Operations has one incoming path, owner approval, so the supervisor can never send a booking straight to Operations.

## Supervisor: code rules first

1. A reply already exists → **finish**.
2. A validated booking exists → **owner_approval**.
3. The message starts with `Owner:` → **marketing**.
4. A typed command (`book | …`, `faq`, `services`) → **reception**.
5. Only an unclear new message reaches the model, which returns `next_role` and a `reason`. Both go to `team.log`.

Code rules are free, instant and always give the same answer. The model is used only where judgement is needed. Each request is capped at `recursion_limit = 15` steps.

## Run

```powershell
cd Day-8
..\.venv\Scripts\python.exe task.py   # the five sign-off tests, on a throwaway database
cd ..
.\.venv\Scripts\python.exe app.py                  # the team in the terminal
.\.venv\Scripts\python.exe -m streamlit run ui.py  # the team as a web app
```

## Sign-off: the five owner tests

| Test | Expected |
|---|---|
| "Do you open on Sunday?" | Reception answers, then finish; no approval asked |
| A complete booking, owner says **yes** | Reception → owner approval → Operations → invoice, and one row saved |
| The same kind of booking, owner says **no** | Decline; the bookings don't change |
| "Owner: write a Diwali post for our car wash" | Marketing → a draft post for review |
| `team.log` | Every step, the supervisor's reasons and both owner decisions are there |

Result of the live run: **5/5 passed**. Reception answered the Sunday question with the [sunday] policy, the approved booking returned an invoice and saved one row, the declined one saved nothing, Marketing drafted a Diwali post, and `team.log` showed the model's routing reasons and both owner decisions.

## Break it on purpose: no code rules, `recursion_limit = 6`

Without rule 1 ("a reply already exists → finish"), the supervisor asks the model again after every step. Nothing tells it the request is done, so it can send the message back to Reception. The graph then loops supervisor → reception → supervisor until it reaches the limit of 6 steps and raises `GraphRecursionError`. The terminal shows "The workflow reached its step limit", and `team.log` shows the same choice repeated. Each pass is another paid model call. That's why the stopping rules are written in code and run before the model is asked.
