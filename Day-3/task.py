r"""Day-3 · LangChain and tests

Generated from the notebook next to this file. Run from this folder:
    ..\.venv\Scripts\python.exe task.py
"""


# # Day 3 · Garage Desk: the first agent, and LangChain
#
# **Today:** rebuild the Day 2 front desk as a LangChain chain (`prompt | llm | parser`) with chat history, then measure it with `tests.csv`: ten customer questions, each with a phrase the answer must include.

import os
import sys

IN_COLAB = "google.colab" in sys.modules
if IN_COLAB:  # Colab: install the SDK and read the key from Secrets
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "langchain", "langchain-groq"], check=True)
    from google.colab import userdata
    os.environ["GROQ_API_KEY"] = userdata.get("GROQ_API_KEY")
else:  # VS Code / terminal: read the project's .env (never printed, never committed)
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
assert os.getenv("GROQ_API_KEY"), "Add GROQ_API_KEY to Colab Secrets or to the project's .env"
MODEL = "openai/gpt-oss-120b"

from langchain_groq import ChatGroq

llm = ChatGroq(model=MODEL, temperature=0.2, max_retries=6)  # retries wait out Groq's per-minute limit

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

SYSTEM = """You are the front desk of {business}.
FACTS:
- Services and prices: oil change Rs 1500, car wash Rs 500, basic inspection Rs 800.
- Open Monday to Saturday, 09:00 to 17:00. Closed on Sundays.
- Appointment times are 09:00, 11:00 and 14:00, with one car per time.
- A booking needs the customer's name, car model, service, date and time.
- The owner approves every booking. Only an approved booking is confirmed with a reference.
- To cancel an approved booking, contact the garage owner.
- Bring your car and booking reference to reception at your confirmed time.
RULES:
- Answer only from the facts. If something isn't in them, say you'll check with the owner.
- Never confirm or promise a booking yourself; say the owner confirms it.
- Quote prices in rupees and reply in under 60 words.{extra}"""


def make_chain(extra: str = "", model=llm):
    prompt = ChatPromptTemplate.from_messages([
        ("system", SYSTEM), MessagesPlaceholder("history"), ("human", "{question}"),
    ]).partial(business="Garage Desk, a car garage", extra=extra)
    return prompt | model | StrOutputParser()


chain = make_chain()

# ## The chain remembers what's in `history`

history = []
for question in ("Hi, I'm Asha. How much is a car wash?", "What's my name, and what did that cost?"):
    answer = chain.invoke({"history": history, "question": question})
    history += [("human", question), ("ai", answer)]
    print(f"Customer: {question}\nBot: {answer}\n")

# ## Your tests: `tests.csv`
#
# Each test starts with an empty history. The check ignores case.

import csv
from pathlib import Path

TESTS_FILE = Path("tests.csv")
if not TESTS_FILE.exists():  # first run: write the ten customer questions from Day 2
    with TESTS_FILE.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["question", "must_include"])
        writer.writerows([
            ("How much is an oil change?", "1500"),
            ("How much does a car wash cost?", "500"),
            ("What is the price of a basic inspection?", "800"),
            ("Is the garage open on Sunday?", "Sunday"),
            ("What time does the garage open?", "09:00"),
            ("Can I book a 2 PM appointment on Monday?", "14:00"),
            ("Who has to approve a booking?", "owner"),
            ("What should I bring for drop-off?", "reference"),
            ("What car detail should I supply when booking?", "model"),
            ("How do I cancel an approved booking?", "owner"),
        ])
with TESTS_FILE.open(encoding="utf-8", newline="") as file:
    TESTS = list(csv.DictReader(file))
print(len(TESTS), "tests loaded from", TESTS_FILE)

def run_tests(ask, cases, show=True) -> tuple[int, list[str]]:
    """Ask every question fresh and check its must_include phrase, ignoring case."""
    passed, answers = 0, []
    for case in cases:
        answer = ask(case["question"])
        ok = case["must_include"].casefold() in answer.casefold()
        passed += ok
        answers.append(answer)
        if show:
            print(f"{'PASS' if ok else 'FAIL'} | {case['question']} | {' '.join(answer.split())}")
    print(f"Pass rate: {passed}/{len(cases)} ({passed / len(cases):.0%})")
    return passed, answers

baseline, baseline_answers = run_tests(lambda q: chain.invoke({"history": [], "question": q}), TESTS)

# ## Improve: change one thing in the prompt and run the tests again

improved_chain = make_chain(extra="\n- Write times in 24-hour HH:MM format and prices as Rs followed by the number.")
improved, _ = run_tests(lambda q: improved_chain.invoke({"history": [], "question": q}), TESTS)
print(f"\nBaseline {baseline}/{len(TESTS)} -> improved {improved}/{len(TESTS)}")

# ## Switch: temperature 1.0, run twice

warm_chain = make_chain(model=ChatGroq(model=MODEL, temperature=1.0, max_retries=6))
first, first_answers = run_tests(lambda q: warm_chain.invoke({"history": [], "question": q}), TESTS, show=False)
second, second_answers = run_tests(lambda q: warm_chain.invoke({"history": [], "question": q}), TESTS, show=False)
changed = sum(a != b for a, b in zip(first_answers, second_answers))
print(f"Warm runs: {first}/{len(TESTS)} and {second}/{len(TESTS)}; {changed} of {len(TESTS)} answers changed wording.")

# Phrase checks measure wording, so they can miss a correct paraphrase or pass a wrong answer that happens to contain the phrase. Read the answers as well as the score.

# ## The same front desk as an agent
#
# An agent is a model in a loop that can call tools. It has none yet; they arrive on Day 4.

from langchain.agents import create_agent

agent = create_agent(llm, tools=[], system_prompt=SYSTEM.format(business="Garage Desk, a car garage", extra=""))
result = agent.invoke({"messages": [("user", "Is the garage open on Sunday?")]})
print(result["messages"][-1].text)

# ## Agent or not?
#
# | Job at the garage | Best fit | Why |
# |---|---|---|
# | Work out the bill for a set of services | Plain code | Fixed prices: a dictionary lookup and a sum |
# | Draft a weekend offer post | One LLM call | Creative text, no lookups needed |
# | Answer a customer and prepare a booking | Agent | Has to decide when to check prices, times and policies, then ask for missing details |

# ## Before Day 4: two functions the agent will need

from datetime import date

SERVICES = {"oil change": 1500, "car wash": 500, "basic inspection": 800}
SLOTS = ("09:00", "11:00", "14:00")


def get_price(service: str) -> str:
    """Look up the fixed price in rupees for one garage service."""
    price = SERVICES.get(service.strip().casefold())
    return f"Rs {price}" if price is not None else f"{service} is not on the service list."


def get_slots(day: date) -> list[str]:
    """List the appointment times offered on a date; none on Sundays or past dates."""
    return list(SLOTS) if day >= date.today() and day.weekday() != 6 else []


print(get_price("oil change"), get_slots(date.today()))
