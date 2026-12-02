r"""Day-8 · An AI workforce with a supervisor: the multi-agent sign-off

Runs the course's five owner tests against the real team in ../team.py
(supervisor + Reception + Marketing + owner approval + Operations).
It uses a throwaway database and log, so your real bookings are not touched.

Run from this folder:
    ..\.venv\Scripts\python.exe task.py

To use the team yourself:  ..\.venv\Scripts\python.exe ..\app.py   (terminal)
                           ..\.venv\Scripts\python.exe -m streamlit run ..\ui.py   (web app)
"""

from contextlib import closing
from datetime import date, timedelta
import logging
from pathlib import Path
import sqlite3
import sys
import tempfile

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from langgraph.types import Command  # noqa: E402

from app import garage_model  # noqa: E402
from team import build_team  # noqa: E402


def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    folder = Path(tempfile.mkdtemp())
    database, log_file = folder / "garage.sqlite3", folder / "team.log"
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    garage = logging.getLogger("garage")
    garage.addHandler(handler)
    garage.setLevel(logging.INFO)

    model = garage_model()
    print("Model:", "Groq" if model else "offline (typed commands only)", "\n")
    team = build_team(database, model)
    day = date.today() + timedelta(days=(7 - date.today().weekday()))  # next Monday
    results = []

    def rows() -> int:
        if not database.is_file():
            return 0
        with closing(sqlite3.connect(database)) as connection:
            return connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]

    def run(message: str, reference: str, owner_says: bool | None = None) -> tuple[bool, dict]:
        config = {"configurable": {"thread_id": reference}, "recursion_limit": 15}
        result = team.invoke({"message": message, "reference": reference}, config)
        asked = bool(result.get("__interrupt__"))
        if asked:
            print("   Owner sees:", result["__interrupt__"][0].value, "->", "yes" if owner_says else "no")
            result = team.invoke(Command(resume=owner_says), config)
        print("  ", result["reply"].replace("\n", "\n   "))
        return asked, result

    def check(name: str, passed: bool) -> None:
        results.append(passed)
        print(f"   {'PASS' if passed else 'FAIL'} · {name}\n")

    print('1) "Do you open on Sunday?"')
    message = "Do you open on Sunday?" if model else "faq"
    asked, result = run(message, "G-S1")
    check("Reception answered, no approval asked", not asked and "booking" not in result)

    print("2) A complete booking, owner says yes")
    before = rows()
    message = (f"I'm Ravi, please book an oil change for my Swift on {day} at 9am" if model
               else f"book | Ravi | Swift | oil change | {day} | 09:00")
    asked, result = run(message, "G-S2", owner_says=True)
    check("owner approval -> Operations -> invoice, one row saved",
          asked and "invoice" in result and rows() == before + 1)

    print("3) The same kind of booking, owner says no")
    before = rows()
    message = message.replace("9am", "11am").replace("09:00", "11:00")
    asked, result = run(message, "G-S3", owner_says=False)
    check("declined, the bookings did not change", asked and rows() == before)

    print('4) "Owner: write a Diwali post for our car wash"')
    asked, result = run("Owner: write a Diwali post for our car wash", "G-S4")
    check("Marketing drafted a post for review", not asked and result["reply"].startswith("Draft for owner review"))

    print("5) team.log: every step and the supervisor's reasons")
    handler.flush()
    log = log_file.read_text(encoding="utf-8").splitlines()
    print("   " + "\n   ".join(log))
    check("the log shows routing reasons and both owner decisions",
          any("Supervisor selected" in line for line in log)
          and any("approved" in line for line in log) and any("declined" in line for line in log))

    print(f"Sign-off: {sum(results)}/{len(results)} tests passed")


if __name__ == "__main__":
    main()
