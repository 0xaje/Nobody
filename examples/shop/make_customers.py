"""Invented customers for the example, the same every time. No real person: names are drawn from lists, every email is
under the reserved domain example.test, and every phone number is in a range kept for fiction (+1 555 01xx) or made up.

    python make_customers.py DIR [COUNT]     writes good.csv, and broken.csv: the same rows with one bad quote at the end
"""
import csv
import io
import json
import random
import sys
from pathlib import Path

FIRST = "Amara Bashir Chidera Danladi Efemena Folake Gbenga Halima Ibrahim Jumoke Kelechi Ladidi Musa Ngozi Obinna Patience Rasheed Simisola Tobiloba Uchenna Yetunde Zainab".split()
LAST = "Abubakar Balogun Chukwuma Dogonyaro Eze-Obi Fashola Gwarzo Haruna Igwebuike Jibrilla Kolawole Lawanson Mohammed Nwachukwu Okonkwo Peterside Sanusi Tinubu-Cole Umeadi Yakubu".split()


def customers(count: int):
    pick = random.Random(7731)
    for number in range(count):
        first, last = pick.choice(FIRST), pick.choice(LAST)
        email = f"{first}.{last}{number:03d}@example.test".lower()
        yield email, f"{first} {last}", json.dumps({"phone": f"+1555{pick.randrange(10**7):07d}", "tier": pick.choice(["gold", "blue"])})


def main() -> None:
    folder, count = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 200
    text = io.StringIO()
    rows = csv.writer(text, lineterminator="\n")
    rows.writerow(["email", "name", "attributes"])
    rows.writerows(customers(count))
    (folder / "good.csv").write_text(text.getvalue(), newline="\n")
    # The report's own trigger: a quoted field with a stray quote, which Go's CSV reader refuses.
    (folder / "broken.csv").write_text(text.getvalue() + 'last@example.test,"Broken "quote" here",{}\n', newline="\n")


if __name__ == "__main__":
    main()
