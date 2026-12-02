# Day 6 · Garage Desk: LangGraph workflow

## Task

Turn the paper drawing into a LangGraph workflow. A classifier with `Literal` intents picks the route, a conditional edge sends the message to the right node, and every branch is tested with streamed output.

## Run the notebook

1. **Colab:** upload **task.ipynb**, add `GROQ_API_KEY` under **Secrets** with notebook access switched on, then **Run all**. The first cell installs what Colab is missing.
2. **VS Code:** open the notebook, pick the project's `.venv` as the kernel and **Run All**. The key is read from the project's `.env`.
3. **Terminal:** `..\.venv\Scripts\python.exe task.py` from this folder runs the same cells as a script.

## Implementation

```mermaid
flowchart TD
    Start([Start]) --> C{Classify the message}
    C -->|question| Q[Answer with tools]
    C -->|booking| B[Draft the booking]
    C -->|other| O[Explain available help]
    Q --> End([End])
    B --> End
    O --> End
```

`GarageState` is a `TypedDict` with `message`, `intent`, `booking` and `reply`. `classify` uses `with_structured_output(Intent)`. `question` is an agent with `get_price`, `get_slots` and `search_faq`. `booking` extracts and validates a draft or asks for missing details. `other` is plain Python. The notebook draws the compiled graph (through the mermaid.ink service) and streams node updates for four messages.

## Expected result

A question reaches **question**, a complete booking reaches **booking** and becomes a draft for the owner, an incomplete booking asks for its missing details, and an unrelated message reaches **other**.

**Saved run:** **4/4** routes correct. The 9 am booking became a draft for the owner, the incomplete one asked for its details, and the cricket question got the polite "I can help with…" reply. The graph picture is saved in the notebook.

**Model:** the saved outputs come from **`openai/gpt-oss-20b`**, not the `openai/gpt-oss-120b` used on the other days. The re-run on 120b hit Groq's free daily limit (200,000 tokens) at the third test, and 20b has its own separate limit. An earlier run on 120b also scored 4/4. The notebook reads `GROQ_MODEL` and uses 120b when it isn't set, and its first output line shows which model ran.

## Files

- **task.ipynb**: the notebook, saved with the outputs of a real run.
- **task.py**: the same cells as a script.
