# A fresh copy every day

`--replace` keeps the last verified copy until the next one has passed, and then removes it. If tonight's job is refused,
yesterday's copy stays until its own time is over.

    # /etc/cron.d/nobody, on the worker, as the user that runs Nobody
    15 3 * * *  nobody  . ~/virtax.env; nobody recover; nobody make shop-prod --policy ~/privacy.yaml --replace; nobody expire
