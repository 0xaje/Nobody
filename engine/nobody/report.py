"""One page about one job, that opens without a server or a network. Every number on it is read from the signed file."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape

COLUMNS = 64

STYLE = """
:root{--page:#F1F5F3;--card:#fff;--ink:#101418;--soft:#4b5a64;--line:#d5dedb;--good:#0b6b4a;--bad:#b3261e;--empty:#e3eae7;--used:#7b9089;--dot:#fff}
@media(prefers-color-scheme:dark){:root{--page:#101418;--card:#1a2126;--ink:#F1F5F3;--soft:#a9b7bf;--line:#2f3a42;--good:#66E3B4;--bad:#ff8a80;--empty:#222A30;--used:#5d6f78;--dot:#101418}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:16px/1.55 Geist,Inter,system-ui,sans-serif}
main{max-width:940px;margin:0 auto;padding:40px 20px 64px}h1{font-size:2rem;line-height:1.2;margin:0 0 6px;text-wrap:balance}h2{font-size:1.15rem;margin:44px 0 10px}
p{margin:0 0 10px;max-width:68ch}.soft{color:var(--soft)}code,pre,.mono{font-family:"JetBrains Mono",ui-monospace,Consolas,monospace;font-size:.86em}
pre{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:14px;overflow-x:auto}
.good{color:var(--good);font-weight:600}.bad{color:var(--bad);font-weight:600}
.wide{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:8px 14px 8px 0;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.maps{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:28px}figure{margin:0}figcaption{margin-bottom:8px}figcaption b{display:block}
svg{display:block;width:100%;height:auto}.e{fill:var(--empty)}.u{fill:var(--used)}.m{fill:var(--bad)}.d{fill:var(--dot)}
.key{display:flex;gap:20px;flex-wrap:wrap;margin:12px 0 0;padding:0;list-style:none}.key svg{width:14px;display:inline-block;vertical-align:-2px;margin-right:6px}
"""


def number(value: object) -> str:
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else "not known" if value is None else escape(str(value))


def when(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%d %B %Y, %H:%M UTC")


def cell(kind: str, x: int = 0, y: int = 0, title: str = "") -> str:
    # A match has a mark of its own as well as a colour.
    dot = f'<circle class="d" cx="{x + 4}" cy="{y + 4}" r="1.6"/>' if kind == "m" else ""
    return f'<g><title>{escape(title)}</title><rect class="{kind}" x="{x}" y="{y}" width="8" height="8" rx="1"/>{dot}</g>'


def picture(name: str, scan: dict | None) -> str:
    if not scan or "map" not in scan:
        return f"<figure><figcaption><b>{escape(name)}</b><span class=soft>This job has no picture of it.</span></figcaption></figure>"
    used, matches = ([int(n) for n in scan["map"][row].split(",")] for row in ("used", "matches"))
    each = scan["pages"] * 4096 / len(used) / (1 << 20)
    cells = []
    for n, (pages, found) in enumerate(zip(used, matches)):
        title = f"{n * each:,.0f} to {(n + 1) * each:,.0f} MiB: {pages:,} pages in use, {found:,} listed values"
        cells.append(cell("m" if found else "u" if pages else "e", n % COLUMNS * 10, n // COLUMNS * 10, title))
    said = f"{number(scan['matches'])} listed values in {number(scan['pages_read'])} of {number(scan['pages'])} pages read"
    high = -(-len(used) // COLUMNS) * 10 - 2
    return (
        f'<figure><figcaption><b>{escape(name)}</b><span class="soft">{said}</span></figcaption>'
        f'<svg viewBox="0 0 {COLUMNS * 10 - 2} {high}" role="img" aria-label="{escape(name)}: {said}">{"".join(cells)}</svg></figure>'
    )


def table(head: tuple[str, ...], rows: list[tuple[object, ...]], numbers: tuple[int, ...] = ()) -> str:
    def line(tag: str, row: tuple[object, ...]) -> str:
        return "<tr>" + "".join(f'<{tag}{" class=n" if n in numbers else ""}>{number(v)}</{tag}>' for n, v in enumerate(row)) + "</tr>"

    return f'<div class="wide"><table><thead>{line("th", head)}</thead><tbody>{"".join(line("td", r) for r in rows)}</tbody></table></div>'


def page(evidence: dict, said: dict) -> str:
    """`said` is what nobody-proof answered about the file when the page was made."""
    checks, artifact = evidence["checks"], evidence.get("artifact") or {}
    before, memory, disks = checks.get("memory_before"), checks.get("memory"), checks.get("disks") or []
    app, bug, apart, keys = (checks.get(n) or {} for n in ("app", "bug", "separation", "credentials"))
    released = said["release"]
    title = "Verified: this copy may be used" if released else f"{evidence['result'].capitalize()}: this copy may not be used"
    whys = "".join(f"<p class=bad>{escape(why)}</p>" for why in [*([evidence["why"]] if "why" in evidence else []), *said["why"]])

    def scans(name: str, scan: dict | None) -> tuple[object, ...]:
        scan = scan or {}
        read = f"{number(scan.get('pages_read'))} of {number(scan.get('pages'))}"
        return (name, scan.get("matches"), scan.get("splits_unresolved"), read)

    passed = {True: "yes", False: "NO", None: "not known"}
    layers = apart.get("source_layers")
    facts = [
        ("The app answers after cleaning", app.get("health")),
        ("Processes and open transactions that are still the same ones", app.get("same_processes")),
        ("The bug, in the source", bug.get("before")),
        ("The bug, in the finished copy", bug.get("after")),
        ("Ways out that were tried, and that worked", f"{number((checks.get('network') or {}).get('tried'))} tried, {number((checks.get('network') or {}).get('reached'))} worked"),
        ("Credentials of the copy that the source refused", f"{number(keys.get('refused_by_source'))} of {number(evidence['policy'].get('credentials'))}"),
        ("Memory layers that still belong to the source", layers),
        ("Disks written anew and compared", passed[apart.get("disks_written_anew")]),
        ("The source is as it was", passed[(checks.get("source") or {}).get("unchanged")]),
    ]
    job = escape(evidence["job"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{job}, Nobody</title><style>{STYLE}</style></head><body><main>
<p class="mono soft">Nobody · {job}</p><h1 class="{'good' if released else 'bad'}">{escape(title)}</h1>{whys}
<p class="soft">Made {when(evidence['made_at'])}. Valid until {when(evidence['expires_at'])}. This page is a view of the signed file: verify that file, not this page.</p>
<h2>Memory, before and after cleaning</h2>
<div class="maps">{picture("Before", before)}{picture("Finished copy", memory)}</div>
<ul class="key soft"><li><svg viewBox="0 0 8 8">{cell("m")}</svg>listed values found</li><li><svg viewBox="0 0 8 8">{cell("u")}</svg>in use, none found</li><li><svg viewBox="0 0 8 8">{cell("e")}</svg>empty</li></ul>
<h2>Listed values by place</h2>
{table(("Place", "Found", "Possibly split", "Pages read"), [scans("Memory, before", before), scans("Memory, finished copy", memory), *(scans(f"Disk {n + 1}, finished copy", d) for n, d in enumerate(disks)), ("virtax's record of the copy", (checks.get("record") or {}).get("values_found"), "", "")], (1, 2, 3))}
<h2>The app, the bug and the source</h2>{table(("What was tried", "Result"), facts)}
<h2>What was not checked</h2><ul>{"".join(f"<li>{escape(one)}</li>" for one in evidence["not_checked"])}</ul>
<h2>Time</h2>{table(("Stage", "Seconds"), [(s["stage"], f"{s.get('seconds', 0):.1f}") for s in evidence["stages"]] + [("all", f"{sum(s.get('seconds', 0) for s in evidence['stages']):.1f}")], (1,))}
<h2>Check it yourself</h2>
<pre>nobody proof verify {job}.proof --trust proof.key.pub
nobody open {job}.proof</pre>
<p class="soft mono">point {escape(str(artifact.get("point")))}<br>policy {escape(str(evidence["policy"].get("digest")))}</p>
</main></body></html>
"""
