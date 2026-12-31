#!/bin/bash
# Runs inside the machine: the same help desk with MySQL 8.0 beside it, and the same bug.
set -euo pipefail
cd /desk
export DEBIAN_FRONTEND=noninteractive
printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d; chmod +x /usr/sbin/policy-rc.d
get() { apt-get -o DPkg::Lock::Timeout=60 -o Acquire::Retries=3 -qq "$@" 2>&1 | tail -n 3 >apt.log || { cat apt.log >&2; return 1; }; }
get update
get install -y --no-install-recommends mysql-server-8.0 python3 python3-pymysql python3-cryptography
printf '%s' "$DESK_TOKEN" >api-token; printf '%s' "$MYSQL_DESK" >mysql-password; printf '%s' "$MYSQL_ROOT" >mysql-root; chmod 600 api-token mysql-*
mkdir -p /run/mysqld && chown mysql /run/mysqld
setsid nohup mysqld --user=mysql --mysqlx=OFF --innodb-buffer-pool-size=128M >mysqld.log 2>&1 </dev/null &
for _ in $(seq 100); do mysqladmin --no-defaults -S /run/mysqld/mysqld.sock ping >/dev/null 2>&1 && break; sleep 0.3; done
python3 - <<'P'
import hashlib, json, sys
sys.path.insert(0, "/desk")
import make_customers, pymysql
read = lambda name: open("/desk/" + name).read()
open_ = pymysql.connect(unix_socket="/run/mysqld/mysqld.sock", user="root", autocommit=True)
run = open_.cursor()
run.execute("CREATE DATABASE desk")
run.execute("USE desk")
run.execute("CREATE TABLE customers(id INT PRIMARY KEY, email VARCHAR(200) NOT NULL UNIQUE, name VARCHAR(100) NOT NULL, phone VARCHAR(30))")
run.execute("CREATE TABLE tickets(id INT PRIMARY KEY AUTO_INCREMENT, customer INT NOT NULL, details JSON NOT NULL, FOREIGN KEY (customer) REFERENCES customers(id))")
run.execute("CREATE TABLE agents(id INT PRIMARY KEY AUTO_INCREMENT, login VARCHAR(50) NOT NULL, token_hash CHAR(64) NOT NULL)")
for number, (email, name, extra) in enumerate(make_customers.customers(205), 1):
    phone = json.loads(extra)["phone"]
    run.execute("INSERT INTO customers VALUES (%s, %s, %s, %s)", (number, email, name, phone))
    details = json.dumps({"subject": f"Order {4000 + number}", "callback": phone, "text": f"Please write to {email}. {name}"})
    run.execute("INSERT INTO tickets(customer, details) VALUES (%s, %s)", (number, details))
# Five have left: only old pages and logs have them.
run.execute("DELETE FROM tickets WHERE customer > 200")
run.execute("DELETE FROM customers WHERE id > 200")
run.execute("INSERT INTO tickets(customer, details) VALUES (1, %s)", (json.dumps({"text": "no subject"}),))
run.execute("INSERT INTO agents(login, token_hash) VALUES ('desk', %s)", (hashlib.sha256(read("api-token").encode()).hexdigest(),))
run.execute("CREATE USER desk@'%%' IDENTIFIED WITH caching_sha2_password BY %s", (read("mysql-password"),))
run.execute("GRANT ALL ON desk.* TO desk@'%'")
run.execute("CREATE USER root@'%%' IDENTIFIED WITH caching_sha2_password BY %s", (read("mysql-root"),))
run.execute("GRANT ALL ON *.* TO root@'%' WITH GRANT OPTION")
run.execute("ALTER USER root@localhost IDENTIFIED WITH caching_sha2_password BY %s", (read("mysql-root"),))
P
touch keep-running
setsid nohup bash -c 'while [ -e keep-running ]; do python3 /desk/desk.py; sleep 0.5; done; exit 0' >desk.log 2>&1 </dev/null &
ask() { python3 ask.py "$@" <api-token; }
for _ in $(seq 60); do ask GET /health >/dev/null 2>&1 && break; sleep 0.3; done
ask GET /customers >&2
ask POST /export >/dev/null
sleep 1
[ "$(ask GET /export)" = '200 "running"' ] || { echo "the export did not die" >&2; tail -3 desk.log >&2; exit 1; }
MYSQL_PWD=$(cat mysql-password) mysql --no-defaults -h 127.0.0.1 -u desk desk -e "DELETE FROM tickets WHERE JSON_EXTRACT(details, '$.subject') IS NULL"
