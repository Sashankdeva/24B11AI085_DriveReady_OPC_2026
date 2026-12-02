import logging
import os
from pathlib import Path
import sys
from uuid import uuid4

from dotenv import load_dotenv
from langgraph.errors import GraphRecursionError
from langgraph.types import Command

from team import build_team


ROOT = Path(__file__).resolve().parent


def owner_decision(draft: dict) -> bool:
    print(f"\nOwner review: {draft['name']} | {draft['car']} | {draft['service']} | "
          f"{draft['day']} at {draft['slot']} | Rs {draft['price']}")
    while True:
        decision = input("Owner approval (yes/no): ").strip().casefold()
        if decision in ("yes", "no"):
            return decision == "yes"
        print("Enter yes or no.")


def garage_model():
    load_dotenv(ROOT / ".env")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if os.getenv("GROQ_API_KEY"):
        from langchain_groq import ChatGroq

        return ChatGroq(model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
                        temperature=0, timeout=30, max_retries=6)  # retries wait out Groq's per-minute limit
    return None


def run_terminal(graph, title: str, *, marketing: bool = False) -> None:
    print(title)
    print("Try services, faq, or book | name | car model | service | YYYY-MM-DD | HH:MM")
    if marketing:
        print("Owners can enter Owner: write a weekend car wash post.")
    print("Type quit to exit.")

    try:
        while True:
            message = input("\n> ").strip()
            if message.casefold() == "quit":
                return
            if not message:
                continue
            request_id = uuid4().hex
            config = {"configurable": {"thread_id": request_id}, "recursion_limit": 15}
            try:
                result = graph.invoke({"message": message, "reference": f"G-{request_id}"}, config)
                if result.get("__interrupt__"):
                    decision = owner_decision(result["__interrupt__"][0].value)
                    result = graph.invoke(Command(resume=decision), config)
                print(result["reply"])
            except GraphRecursionError:
                print("The workflow reached its step limit. Please try again.")
            except Exception as error:
                logging.getLogger("garage").warning("Request %s failed with %s", request_id, type(error).__name__)
                print("The request could not be completed. Check team.log for the error type.")
    except (EOFError, KeyboardInterrupt):
        print("\nGarage Desk closed.")


def main() -> None:
    sys.stdout.reconfigure(errors="replace")  # Windows consoles can't print every character a model returns
    logging.basicConfig(filename=ROOT / "team.log", level=logging.INFO,
                        format="%(asctime)s %(name)s %(message)s")
    graph = build_team(ROOT / "data" / "garage.sqlite3", garage_model(), connect=True)
    run_terminal(graph, "Garage Desk | Day 8 terminal demo", marketing=True)


if __name__ == "__main__":
    main()
