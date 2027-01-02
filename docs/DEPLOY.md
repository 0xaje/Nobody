# Run it for a team

Everything in this repository is free to use under its licence, and that is the whole product: organisation-wide rules, roles and projects, single
sign-on, schedules, connected machines, adapters, the audit log and reports over several services. There is no licence key,
no account with us, no message home and no part that stops working without payment. Nobody is sold today. If that changes, what
is here stays free.

## One service for a team

Nobody runs on the host where virtax's worker runs, as it reads memory there. It listens on that computer only. Something in front of
it adds https.

    sudo cp deploy/nobody.service /etc/systemd/system/      # look at the paths in it first
    sudo systemctl enable --now nobody
    sudo caddy run --config deploy/Caddyfile                # or any other proxy that passes the Host header on

With `--url https://nobody.example.com`, the service takes requests for that name and no other.
Sign-in with the organisation's accounts (OpenID Connect): `nobody sso set https://accounts.example.com CLIENT_ID < secret`. Somebody gets in
only when a person with their email was added: `nobody person add ada --role developer --email ada@example.com`.

## Rules for everybody

    nobody policy rule approval on        # another person approves each copy
    nobody policy rule separate on        # a copy stands on no layer of its source
    nobody policy rule most_hours 48
    nobody policy rule keep_days 400      # how long signed files and journals are kept

A policy that is less strict makes no copy, whoever wrote it. `nobody policy comply` checks those that are in use.

## Several services, one report

Each host has its own service, its own key and its own log. One report over them all:

    nobody records report --days 90 --name frankfurt --out frankfurt.json      # on each
    nobody records combine frankfurt.json lagos.json --out all.html            # anywhere

## Keep it

    nobody records backup --out nobody.tar.gz            # journals, signed files, log, people. No secret is in it
    nobody records backup --out all.tar.gz --with-secrets    # with the signing key: keep it as you keep that
    nobody records check                                 # whether the log is whole and every signed file genuine

`nobody records restore FILE` brings it back into an empty place. Copies themselves are in virtax and are made again, not backed up.

## What it does not have

One service does not run on several hosts at once: a machine's memory is read where the machine is. There is no billing, and no
hosted service of ours. Whoever is root on the host can go around every role: see [the threat model](../THREAT-MODEL.md).
