#!/bin/bash
# Asks the desk for something with the token on standard input. Prints "accepted" or "refused".
set -euo pipefail
said=$(python3 /desk/ask.py GET /tickets)
case $said in 200*) echo accepted ;; 401*) echo refused ;; *) echo "an answer that is neither" >&2; exit 2 ;; esac
