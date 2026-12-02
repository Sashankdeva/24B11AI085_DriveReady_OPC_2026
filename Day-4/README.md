# Day 4 · Garage Desk: Tools, structured output and Google Sheets

## Task

Give the agent tools: `get_price` and `get_slots`. Turn five messy customer messages into clean `Booking` records, and save a booking request to Google Sheets with a `log_booking` tool.

## Run the notebook

1. **Colab:** upload **task.ipynb**, add `GROQ_API_KEY` under **Secrets** with notebook access switched on, then **Run all**. The first cell installs what Colab is missing.
2. **VS Code:** open the notebook, pick the project's `.venv` as the kernel and **Run All**. The key is read from the project's `.env`.
3. **Terminal:** `..\.venv\Scripts\python.exe task.py` from this folder runs the same cells as a script.

## Implementation

`BookingRequest` is what the model fills in (anything may be missing; times are normalised to HH:MM). `Booking` is the strict record: the service must be on the menu, the day open, and the time offered. The trace cell counts model and tool calls; the **Break it** cell renames a tool to `tool1` ("does stuff"). `log_booking` validates the record and writes one row per name, date and time, updating that row on a repeat save so nothing is duplicated. It says the owner still decides. The last cell writes the 15 facts to `garage_facts.txt` for Day 5.

**Sheets setup.** In Colab, set `SHEET_ID` and authorise your Google account when asked. Locally, put a service-account `credentials.json` in the project folder, share the sheet with its `client_email` as Editor, and set `GARAGE_SHEET_ID` in `.env`. Without a sheet, `log_booking` only previews the row.

## Expected result

- Messages 1, 2 and 4 become valid bookings, message 3 is a question, and message 5 asks for the missing name, car and service.
- The agent calls `get_price` and `get_slots` by itself, and `log_booking` saves Asha Demo's oil change to the **Garage Desk bookings** sheet.

**Saved run:** Three valid bookings, one question and one incomplete message. The trace shows 3 model calls and 2 tool calls. The agent still called `tool1`, but only by guessing from the question. `log_booking` saved Asha Demo's oil change to the sheet, and the agent said the owner will review it.

## Files

- **task.ipynb**: the notebook, saved with the outputs of a real run.
- **task.py**: the same cells as a script.
- **garage_facts.txt**: written by the notebook.
