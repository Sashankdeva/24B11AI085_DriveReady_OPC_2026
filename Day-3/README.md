# Day 3 · Garage Desk: LangChain and tests

## Task

Rebuild the front desk as a LangChain chain and measure it. `tests.csv` holds the ten customer questions from Day 1, each with a phrase the answer must include.

## Run the notebook

1. **Colab:** upload **task.ipynb**, add `GROQ_API_KEY` under **Secrets** with notebook access switched on, then **Run all**. The first cell installs what Colab is missing.
2. **VS Code:** open the notebook, pick the project's `.venv` as the kernel and **Run All**. The key is read from the project's `.env`.
3. **Terminal:** `..\.venv\Scripts\python.exe task.py` from this folder runs the same cells as a script.

## Implementation

`ChatPromptTemplate` (with `{business}` and a `MessagesPlaceholder` for history) feeds `ChatGroq`, then `StrOutputParser`. Each test runs with an empty history and a case-insensitive phrase check. The notebook then changes one prompt rule and reruns, runs twice at temperature 1.0 and counts answers that changed, shows the same desk as an agent with no tools, labels three garage jobs (plain code, one LLM call, agent) and defines the two functions that become tools on Day 4.

## Expected result

Every test should pass: prices, Sunday closure, opening time, the 14:00 slot, owner approval, drop-off, car details and cancellation. Phrase checks measure wording, so read the answers as well as the score.

**Saved run:** **10/10** at baseline, **10/10** after the prompt change, and **10/10** in both temperature-1.0 runs, with 8 of 10 answers worded differently between those two runs.

## Files

- **task.ipynb**: the notebook, saved with the outputs of a real run.
- **task.py**: the same cells as a script.
- **tests.csv**: written by the notebook.
