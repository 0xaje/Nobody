"""ask.py METHOD PATH: asks the desk with the token on standard input. Prints the answer's code and what it says."""
import sys
import urllib.error
import urllib.request

wanted = urllib.request.Request("http://127.0.0.1:8000" + sys.argv[2], method=sys.argv[1], headers={"X-Token": sys.stdin.readline().strip()})
try:
    with urllib.request.urlopen(wanted, timeout=10) as said:
        print(said.status, said.read().decode())
except urllib.error.HTTPError as said:
    print(said.code, "refused")
