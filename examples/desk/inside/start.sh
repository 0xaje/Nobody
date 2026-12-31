#!/bin/bash
# Runs inside the machine: fills the desk's database with invented customers, starts it, and brings out its bug.
set -euo pipefail
cd /desk
printf '%s' "$DESK_TOKEN" >api-token; chmod 600 api-token
python3 - <<'P'
import hashlib, json, sqlite3, sys
sys.path.insert(0, "/desk")
import make_customers
open_ = sqlite3.connect("desk.db")
open_.execute("PRAGMA journal_mode = WAL")
open_.executescript("""
CREATE TABLE customers(id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, phone TEXT);
CREATE INDEX by_folded_email ON customers(email COLLATE NOCASE);
CREATE TABLE tickets(id INTEGER PRIMARY KEY, customer INTEGER NOT NULL REFERENCES customers(id), details TEXT NOT NULL);
CREATE TABLE agents(id INTEGER PRIMARY KEY, login TEXT NOT NULL, token_hash TEXT NOT NULL);
""")
for number, (email, name, extra) in enumerate(make_customers.customers(205), 1):
    phone = json.loads(extra)["phone"]
    open_.execute("INSERT INTO customers VALUES (?, ?, ?, ?)", (number, email, name, phone))
    details = json.dumps({"subject": f"Order {4000 + number}", "callback": phone, "text": f"Please write to {email}. {name}"})
    open_.execute("INSERT INTO tickets(customer, details) VALUES (?, ?)", (number, details))
open_.commit()
# Five have left: only old pages have them.
open_.execute("DELETE FROM tickets WHERE customer > 200")
open_.execute("DELETE FROM customers WHERE id > 200")
# One ticket that the export cannot read.
open_.execute("INSERT INTO tickets(customer, details) VALUES (1, ?)", (json.dumps({"text": "no subject"}),))
open_.execute("INSERT INTO agents(login, token_hash) VALUES ('desk', ?)", (hashlib.sha256(open("api-token").read().encode()).hexdigest(),))
open_.commit()
# Ended without a clean close, as a crash would, so that the log stays.
import os
os._exit(0)
P
touch keep-running
setsid nohup bash -c 'while [ -e keep-running ]; do python3 /desk/desk.py; sleep 0.5; done; exit 0' >desk.log 2>&1 </dev/null &
ask() { python3 ask.py "$@" <api-token; }
for _ in $(seq 60); do ask GET /health >/dev/null 2>&1 && break; sleep 0.3; done
ask GET /customers >&2
ask POST /export >/dev/null
sleep 1
[ "$(ask GET /export)" = '200 "running"' ] || { echo "the export did not die" >&2; exit 1; }
# With the bad ticket gone, a new export would finish, if the lock were free.
python3 -c 'import sqlite3; c = sqlite3.connect("/desk/desk.db"); c.execute("DELETE FROM tickets WHERE details LIKE ?", ("%no subject%",)); c.commit()'
