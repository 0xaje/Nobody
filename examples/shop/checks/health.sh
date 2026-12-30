#!/bin/bash
# Changes nothing: the app answers, the database answers through it, and the tables agree with each other.
set -euo pipefail
cd /shop
curl -fsS -o /dev/null http://127.0.0.1:9000/health
total=$(curl -fsS -u "shop:$(cat api-token)" 'http://127.0.0.1:9000/api/subscribers?per_page=1' | sed 's/.*"total":\([0-9]*\).*/\1/')
rows=$(psql -qXAt -h 127.0.0.1 -U listmonk -c "SELECT count(*) FROM subscribers s JOIN subscriber_lists l ON l.subscriber_id = s.id")
[ "$total" -gt 0 ] && [ "$total" = "$rows" ] || { echo "the app counts $total customers, the tables $rows" >&2; exit 1; }
echo "healthy: $total customers"
