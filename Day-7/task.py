r"""Day-7 · Owner approval and hand-offs (VS Code)

Two roles with the owner between them:
    Reception (talks to the customer) -> owner_approval (pauses) -> Operations (saves) | decline

Run from this folder:
    ..\.venv\Scripts\python.exe task.py          # the owner tests, with scripted yes/no answers
    ..\.venv\Scripts\python.exe task.py --chat   # type requests and approve them yourself
"""

import argparse
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import sys
import tempfile

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.graph import END, START, StateGraph  # noqa: E402
from langgraph.types import Command  # noqa: E402

import agents  # noqa: E402
from app import garage_model, run_terminal  # noqa: E402
from team import TeamState, after_approval, decline, owner_approval  # noqa: E402


def build_graph(database: Path, model, save_before_asking: bool = False):
    """The four-node approval graph. save_before_asking=True is the 'break it' version."""
    saves = []

    def reception(state: TeamState) -> dict:
        return agents.reception(state["message"], database, model)

    def approval(state: TeamState) -> dict:
        if save_before_asking:  # BUG on purpose: saves before the owner has answered
            saves.append(state["reference"])
            agents.operations(database, state["reference"], state["booking"])
        return owner_approval(state)

    def operations(state: TeamState) -> dict:
        return agents.operations(database, state["reference"], state["booking"])

    graph = StateGraph(TeamState)
    graph.add_node("reception", reception)
    graph.add_node("owner_approval", approval)
    graph.add_node("operations", operations)
    graph.add_node("decline", decline)
    graph.add_edge(START, "reception")
    graph.add_conditional_edges("reception", lambda state: "booking" in state,
                                {True: "owner_approval", False: END})
    graph.add_conditional_edges("owner_approval", after_approval)
    graph.add_edge("operations", END)
    graph.add_edge("decline", END)
    compiled = graph.compile(checkpointer=InMemorySaver())
    compiled.saves = saves
    return compiled


def rows(database: Path) -> int:
    if not database.is_file():
        return 0
    with closing(sqlite3.connect(database)) as connection:
        return connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]


def send(graph, message: str, owner_says: bool | None, reference: str) -> tuple[bool, str]:
    """Run one request; if it pauses for the owner, answer with owner_says. Returns (asked, reply)."""
    config = {"configurable": {"thread_id": reference}}
    result = graph.invoke({"message": message, "reference": reference}, config)
    asked = bool(result.get("__interrupt__"))
    if asked:
        print("   Owner sees:", result["__interrupt__"][0].value, "->", "yes" if owner_says else "no")
        result = graph.invoke(Command(resume=owner_says), config)
    return asked, result["reply"]


def owner_tests(model) -> None:
    database = Path(tempfile.mkdtemp()) / "day7.sqlite3"
    graph = build_graph(database, model)
    day = date.today() + timedelta(days=(7 - date.today().weekday()))  # next Monday
    results = []

    def check(name: str, passed: bool) -> None:
        results.append(passed)
        print(f"   {'PASS' if passed else 'FAIL'} · {name}\n")

    print("1) A booking the owner approves")
    before = rows(database)
    asked, reply = send(graph, f"book | Ravi | Swift | oil change | {day} | 09:00", True, "G-T1")
    print("  ", reply.replace("\n", "\n   "))
    check("owner was asked, invoice returned, one row saved", asked and "INVOICE" in reply and rows(database) == before + 1)

    print("2) A booking the owner declines")
    before = rows(database)
    message = (f"I'm Meena, please book a car wash for my i20 on {day} at 11am" if model
               else f"book | Meena | i20 | car wash | {day} | 11:00")
    asked, reply = send(graph, message, False, "G-T2")
    print("  ", reply)
    check("owner was asked, nothing saved", asked and rows(database) == before)

    print("3) An invalid booking never reaches the owner")
    asked, reply = send(graph, f"book | Arjun | Creta | tyre change | {day} | 10:00", True, "G-T3")
    print("  ", reply)
    check("Pydantic stopped it before the owner was asked", not asked and rows(database) == before)

    print("4) Break it on purpose: save above interrupt()")
    broken_db = Path(tempfile.mkdtemp()) / "broken.sqlite3"
    broken = build_graph(broken_db, model, save_before_asking=True)
    send(broken, f"book | Asha | Swift | car wash | {day} | 14:00", True, "G-B1")
    print(f"   Approved once: the save line ran {len(broken.saves)} times, rows = {rows(broken_db)}")
    send(broken, f"book | Kiran | i20 | oil change | {day} | 11:00", False, "G-B2")
    print(f"   Declined: rows = {rows(broken_db)} (the declined booking was saved anyway)")
    check("the broken version saves without a yes", rows(broken_db) == 2)

    print(f"Owner tests: {sum(results)}/{len(results)} passed")


def main() -> None:
    parser = argparse.ArgumentParser(description="Day 7 approval graph")
    parser.add_argument("--chat", action="store_true", help="type requests and approve them yourself")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    model = garage_model()
    print("Model:", "Groq" if model else "offline (typed book | ... commands only)", "\n")
    if args.chat:
        graph = build_graph(PROJECT / "data" / "day7.sqlite3", model)
        print(graph.get_graph().draw_mermaid())
        run_terminal(graph, "Garage Desk | Day 7")
    else:
        owner_tests(model)


if __name__ == "__main__":
    main()
