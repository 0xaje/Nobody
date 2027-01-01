# Nobody in CI

`run.py` takes a verified copy of production, opens it as a sealed machine, runs your test against it and always removes it.
It needs a runner of your own where virtax and Nobody are installed: hosted runners have no copy of your production.

GitHub:

```yaml
on: pull_request
jobs:
  against-production:
    # Never for a fork: its test would run on your runner.
    if: github.event.pull_request.head.repo.full_name == github.repository
    runs-on: [self-hosted, nobody]
    steps:
      - uses: actions/checkout@v4
      - uses: 0xaje/Nobody@main
        with: {policy: privacy.yaml, test: ./try-the-fix.sh}
```

`env-file: /home/runner/virtax.env` names a file on the runner with virtax's address and token, so that neither is in the workflow
or its log. The step's output `result` is `passed`, `failed` or `untested`. [public-run.yml](../.github/workflows/public-run.yml)
uses this action on GitHub's own machine, with an example in place of production.

GitLab: [gitlab.yml](gitlab.yml). Anything else: run `ci/run.py` and look at its exit code. 0: the test passed. 1: it failed.
3: there was no copy that may be used, so nothing was tested. That is not a pass.

A valid copy made under the same policy is used again, so most runs start in seconds. The machine is sealed: the test reaches it
through virtax, and it reaches nothing.
