# Runs inside the machine. Its own commands to Redis go through standard input, not through arguments.
set -euo pipefail
cd /shop
apt-get install -y -qq --no-install-recommends redis-server >/dev/null 2>&1
umask 077
[ -s redis-password ] || od -An -tx1 -N16 /dev/urandom | tr -d ' \n' >redis-password
mkdir -p redis
printf 'bind 127.0.0.1\nport 6379\ndir /shop/redis\nappendonly yes\nsave 60 1\ndaemonize no\nrequirepass %s\n' "$(cat redis-password)" >redis/redis.conf
redis-cli -p 6379 ping >/dev/null 2>&1 || setsid nohup bash -c 'redis-server /shop/redis/redis.conf; exit 0' >redis/log 2>&1 </dev/null &
REDISCLI_AUTH=$(cat redis-password); export REDISCLI_AUTH
for _ in $(seq 50); do redis-cli ping 2>/dev/null | grep -q PONG && break; sleep 0.1; done
{
    echo FLUSHALL
    psql -qXAt -F '|' -h 127.0.0.1 -U listmonk -c "SELECT id, email, name, attribs->>'phone' FROM subscribers ORDER BY id"
    for n in 1 2 3; do echo "90$n|left.long.ago$n@example.test|Someone Before$n|+1555770010$n"; done
} | awk -F '|' '
    NF < 4 { print; next }
    {
        printf "SET session:%s \"{\\\"id\\\":%s,\\\"email\\\":\\\"%s\\\",\\\"name\\\":\\\"%s\\\",\\\"phone\\\":\\\"%s\\\"}\" EX 864000\n", $2, $1, $2, $3, $4
        printf "HSET customer-by-email %s %s\n", $2, $1
        printf "ZADD last-seen %s %s\n", 1798700000 + $1, $2
        if ($1 % 3 == 0) printf "SADD online %s\n", $2
        printf "RPUSH mail-queue %s\n", $2
    }' | redis-cli --no-auth-warning | sort | uniq -c | sort -rn | head -3 >&2
echo "Redis holds $(redis-cli --no-auth-warning DBSIZE) keys"
