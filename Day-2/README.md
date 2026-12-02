# Day 2 · Garage Desk: Prompts, memory and JSON

## Task

Give the front desk a catalogue, a system prompt built from parts (role, facts, menu, rules) and a memory of the last `MAX_TURNS` exchanges. Then classify messages, return a booking as JSON, and see what happens when memory is too short.

## Run the notebook

1. **Colab:** upload **task.ipynb**, add `GROQ_API_KEY` under **Secrets** with notebook access switched on, then **Run all**. The first cell installs what Colab is missing.
2. **VS Code:** open the notebook, pick the project's `.venv` as the kernel and **Run All**. The key is read from the project's `.env`.
3. **Terminal:** `..\.venv\Scripts\python.exe task.py` from this folder runs the same cells as a script.

## Implementation

`SERVICES` is the catalogue dict and `quote()` is the documented price function. `chat_session()` sends the system prompt plus recent history on every call. The exercises cover: removing the rules (the bot then promises a 9 am slot), a few-shot classifier (3 examples, 5 new messages), JSON parsed with `json.loads` inside `try/except` (including a broken sample), and `MAX_TURNS = 2` forgetting the customer's name. `INTERACTIVE = True` opens a free chat.

## Expected result

- The chat remembers Asha's request and quotes two car washes at **Rs 1000** without promising a time.
- Without the RULES, the bot books what it can't promise; with them, it defers to the owner.
- With `MAX_TURNS = 2`, the name from the first exchange is forgotten.

**Saved run:** The chat remembered the request and quoted Rs 1000. Without the RULES the bot promised the 9 am slot. Classifier **5/5**, JSON parsed and the broken sample caught, and with `MAX_TURNS = 2` the name was forgotten.

## Files

- **task.ipynb**: the notebook, saved with the outputs of a real run.
- **task.py**: the same cells as a script.
