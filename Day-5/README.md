# Day 5 · Garage Desk: Memory and RAG

## Task

Let the agent look things up and remember each customer. The 15 garage facts go into ChromaDB, one fact per chunk, behind a `search_faq` tool. A checkpointer keeps each thread's history.

## Run the notebook

1. **Colab:** upload **task.ipynb**, add `GROQ_API_KEY` under **Secrets** with notebook access switched on, then **Run all**. The first cell installs what Colab is missing.
2. **VS Code:** open the notebook, pick the project's `.venv` as the kernel and **Run All**. The key is read from the project's `.env`.
3. **Terminal:** `..\.venv\Scripts\python.exe task.py` from this folder runs the same cells as a script.

## Implementation

`search_faq` returns the closest passages with their fact IDs; its docstring lists the topics it covers. The agent is the Day 4 agent plus `search_faq` and `InMemorySaver`. Two threads show separate memory. The **Break it** question asks about free pickup, which no fact covers. The sign-off runs the ten Day 3 tests plus five policy tests, each in a fresh thread, and writes every answer to `day5_tests.csv`. The notebook reads `../Day-4/garage_facts.txt` and `../Day-3/tests.csv` when they exist; otherwise it uses its own copies.

## Expected result

- customer-b has no name until Meena introduces herself; customer-a is still Ravi.
- Free pickup isn't in the facts, so the agent doesn't invent it.
- The sign-off target is **80%**.

**Saved run:** **Sign-off 13/15 = 87%** (target 80%). The two failures: the agent asked *which* Monday instead of naming 14:00, and it said the declined slot is "released and available" where the test expects "open". The memory threads and the uncovered-question check behaved as expected.

## Files

- **task.ipynb**: the notebook, saved with the outputs of a real run.
- **task.py**: the same cells as a script.
- **day5_tests.csv**: written by the notebook.
