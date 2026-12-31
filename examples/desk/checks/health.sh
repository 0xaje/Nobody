#!/bin/bash
# Changes nothing: the desk answers, and it counts as many tickets as customers.
set -euo pipefail
ask() { python3 /desk/ask.py "$@" </desk/api-token; }
customers=$(ask GET /customers); tickets=$(ask GET /tickets)
[ "$customers" = "$tickets" ] && [ "${customers#200 }" -gt 0 ] || { echo "customers $customers, tickets $tickets" >&2; exit 1; }
echo "healthy: ${customers#200 } customers"
