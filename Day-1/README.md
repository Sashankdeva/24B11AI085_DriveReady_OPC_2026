# Day 1 · Garage Desk: First API call

## Task

Answer garage customers with one raw API call. The system prompt holds **5 facts** and **3 rules**, and the bot answers **3 real customer questions**: a price, a Sunday visit, and a request for a service the garage doesn't offer.

## Run the notebook

1. **Colab:** upload **task.ipynb**, add `GROQ_API_KEY` under **Secrets** with notebook access switched on, then **Run all**. The first cell installs what Colab is missing.
2. **VS Code:** open the notebook, pick the project's `.venv` as the kernel and **Run All**. The key is read from the project's `.env`.
3. **Terminal:** `..\.venv\Scripts\python.exe task.py` from this folder runs the same cells as a script.

## Implementation

The notebook calls Groq's chat completions API with the `groq` SDK (`openai/gpt-oss-120b`) and prints each answer with its token usage. The **Your 10%** cells then compare temperature 0.2 and 1.2 on a tagline, ask about electric cars and a Kakinada branch with and without the facts, show that two separate calls share no memory while one messages list does, and compare English and Telugu token counts.

## Expected result

- Oil change: **Rs 1500**.
- Sunday: closed, so it offers Monday to Saturday.
- AC repair: not listed, so it checks with the owner and confirms nothing.
- Without the facts, the model **invents** electric-car servicing and a nearby branch. That's the hallucination the facts prevent.

**Saved run:** All three answers follow the facts and rules: Rs 1500, closed on Sunday, and AC repair referred to the owner with nothing confirmed. Without the facts, the model invented electric-car servicing and a Kakinada branch. English used 78 prompt tokens and Telugu 81.

## Files

- **task.ipynb**: the notebook, saved with the outputs of a real run.
- **task.py**: the same cells as a script.
