r"""Day-1 · First API call

Generated from the notebook next to this file. Run from this folder:
    ..\.venv\Scripts\python.exe task.py
"""


# # Day 1 · Garage Desk: how LLMs work and the first API call
#
# **Business:** Garage Desk, a car garage. It offers an oil change (Rs 1500), a car wash (Rs 500) and a basic inspection (Rs 800), Monday to Saturday, with three appointment times a day. The owner approves every booking.
#
# **Today:** call Groq directly with the Python SDK. The system prompt gives the model **5 facts and 3 rules**, and we ask **3 real customer questions**. Then we try temperature, hallucination, memory and tokens.
#
# Run the cells top to bottom. In Colab, add `GROQ_API_KEY` under **Secrets** first.

import os
import sys

IN_COLAB = "google.colab" in sys.modules
if IN_COLAB:  # Colab: install the SDK and read the key from Secrets
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "groq"], check=True)
    from google.colab import userdata
    os.environ["GROQ_API_KEY"] = userdata.get("GROQ_API_KEY")
else:  # VS Code / terminal: read the project's .env (never printed, never committed)
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
assert os.getenv("GROQ_API_KEY"), "Add GROQ_API_KEY to Colab Secrets or to the project's .env"
MODEL = "openai/gpt-oss-120b"

from groq import Groq

client = Groq(max_retries=6)  # reads GROQ_API_KEY; retries wait out the free tier's per-minute limit


def ask(messages: list[dict], temperature: float = 0.2):
    """One call to the chat completions API: model + messages in, choices + usage out."""
    return client.chat.completions.create(model=MODEL, messages=messages, temperature=temperature)

# ## The system prompt: 5 facts, 3 rules

FACTS = [
    "Services and prices: oil change Rs 1500, car wash Rs 500, basic inspection Rs 800.",
    "Open Monday to Saturday, 09:00 to 17:00. Closed on Sundays.",
    "Appointment times are 09:00, 11:00 and 14:00, with one car per time.",
    "A booking needs the customer's name, car model, service, date and time.",
    "The owner approves every booking. Only an approved booking is confirmed with a reference.",
]
RULES = [
    "Answer only from the facts. If something isn't in them, say you'll check with the owner.",
    "Never confirm or promise a booking yourself; say the owner confirms it.",
    "Quote prices in rupees and reply in under 60 words.",
]
SYSTEM = ("You are the front desk of Garage Desk, a car garage.\nFACTS:\n"
          + "\n".join(f"- {fact}" for fact in FACTS)
          + "\nRULES:\n" + "\n".join(f"- {rule}" for rule in RULES))
print(SYSTEM)

# ## Three real customer questions

QUESTIONS = [
    ("How much is an oil change?", "Rs 1500."),
    ("Can I bring my Swift in on Sunday morning?", "No: closed on Sundays; offers Monday to Saturday."),
    ("Can you fix my AC and confirm it for 11 tomorrow?",
     "AC repair isn't listed, so it checks with the owner and does not confirm anything."),
]
for question, expected in QUESTIONS:
    response = ask([{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}])
    usage = response.usage
    print(f"Customer: {question}\nBot: {response.choices[0].message.content}\nExpected: {expected}")
    print(f"Tokens: prompt {usage.prompt_tokens}, reply {usage.completion_tokens}, total {usage.total_tokens}\n")

# ## Your 10%: try it different ways
#
# **Temperature:** the same request three times at 0.2, then three times at 1.2.

for temperature in (0.2, 1.2):
    print(f"temperature {temperature}")
    for _ in range(3):
        reply = ask([{"role": "user", "content": "Write a one-line tagline for Garage Desk, a car garage."}],
                    temperature=temperature).choices[0].message.content
        print("  ", reply.strip())

# **Hallucination:** the same question with and without the facts. Without them, the model has nothing to stop it inventing an answer.

question = "Do you service electric cars, and is there a branch in Kakinada?"
no_facts = "You are the front desk of Garage Desk, a car garage. Reply in under 60 words."
for label, system in (("with FACTS", SYSTEM), ("without FACTS", no_facts)):
    reply = ask([{"role": "system", "content": system}, {"role": "user", "content": question}])
    print(f"{label}: {reply.choices[0].message.content}\n")

# **No memory:** two separate calls know nothing about each other. Put both in one messages list and the model can see the name.

ask([{"role": "user", "content": "My name is Ravi."}])
separate = ask([{"role": "user", "content": "What is my name?"}]).choices[0].message.content
together = ask([
    {"role": "user", "content": "My name is Ravi."},
    {"role": "assistant", "content": "Nice to meet you, Ravi!"},
    {"role": "user", "content": "What is my name?"},
]).choices[0].message.content
print("Separate calls:", separate, "\n\nOne messages list:", together)

# **Tokens:** the same question in English and in Telugu. Compare `prompt_tokens`.

for language, question in (("English", "How much is an oil change?"), ("Telugu", "ఆయిల్ చేంజ్ ధర ఎంత?")):
    usage = ask([{"role": "user", "content": question}]).usage
    print(f"{language}: {usage.prompt_tokens} prompt tokens")

# ## Before Day 2: the 10 questions customers ask most
#
# 1. How much is an oil change?
# 2. How much does a car wash cost?
# 3. What is the price of a basic inspection?
# 4. Is the garage open on Sunday?
# 5. What time does the garage open?
# 6. Can I book a 2 PM appointment on Monday?
# 7. Who has to approve a booking?
# 8. What should I bring for drop-off?
# 9. What car detail should I supply when booking?
# 10. How do I cancel an approved booking?
