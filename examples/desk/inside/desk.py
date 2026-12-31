"""A small help desk, made up for Nobody: customers write tickets, and an export makes a file of them. Python and SQLite, or
MySQL when /desk/mysql-password is there. GET /health, /customers, /tickets; POST /export and GET /export. All but /health need the API token.

It has a bug on purpose, of a kind that is common: an export that meets a ticket it cannot read dies while it holds a
lock. Every export after that waits for ever, until the program is started again. The rest goes on working.
"""

import hashlib
import json
import os
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

exporting = threading.Lock()
state = {"export": "none"}
own = threading.local()
# Seen lately, as an app keeps them: so customers are in its memory too.
seen: dict[int, dict] = {}


def ask(sql: str, *given: object) -> list[tuple]:
    if not hasattr(own, "open"):
        if os.path.exists("/desk/mysql-password"):
            import pymysql

            password = open("/desk/mysql-password").read().strip()
            own.open = pymysql.connect(host="127.0.0.1", user="desk", password=password, database="desk", autocommit=True).cursor()
        else:
            own.open = sqlite3.connect("/desk/desk.db", timeout=5)
    if isinstance(own.open, sqlite3.Connection):
        return own.open.execute(sql, given).fetchall()
    own.open.execute(sql.replace("?", "%s"), given)
    return own.open.fetchall()


def export() -> None:
    state["export"] = "waiting"
    exporting.acquire()
    state["export"] = "running"
    lines = [f"{json.loads(details)['subject']},{email}" for email, details in ask("SELECT c.email, t.details FROM tickets t JOIN customers c ON c.id = t.customer")]
    with open("/desk/export.csv", "w") as file:
        file.write("\n".join(lines))
    os.remove("/desk/export.csv")
    state["export"] = "finished"
    exporting.release()


class Desk(BaseHTTPRequestHandler):
    def answer(self, code: int, said: object) -> None:
        body = json.dumps(said).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def allowed(self) -> bool:
        given = hashlib.sha256(self.headers.get("X-Token", "").encode()).hexdigest()
        ok = bool(ask("SELECT 1 FROM agents WHERE token_hash = ?", given))
        if not ok:
            self.answer(401, "a token is needed")
        return ok

    def do_GET(self) -> None:
        if self.path == "/health":
            return self.answer(200, "ok")
        if not self.allowed():
            return None
        if self.path == "/customers":
            for number, email, name, phone in ask("SELECT id, email, name, phone FROM customers"):
                seen[number] = {"email": email, "name": name, "phone": phone}
            return self.answer(200, len(seen))
        if self.path == "/tickets":
            return self.answer(200, ask("SELECT count(*) FROM tickets")[0][0])
        if self.path == "/export":
            return self.answer(200, state["export"])
        return self.answer(404, "nothing here")

    def do_POST(self) -> None:
        if self.allowed() and self.path == "/export":
            threading.Thread(target=export, daemon=True).start()
            self.answer(202, "started")

    def log_message(self, *said: object) -> None:
        pass


if __name__ == "__main__":
    # Kept open by the main thread as long as the desk runs.
    ask("SELECT count(*) FROM customers")
    ThreadingHTTPServer(("0.0.0.0", 8000), Desk).serve_forever()
