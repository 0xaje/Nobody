"""The report of a job as a PDF, for who files paper. Written here directly, as it needs text, lines and small squares only."""

from __future__ import annotations

from .report import number, when

WIDE, HIGH, EDGE = 595, 842, 50
INK, SOFT, GOOD, BAD, EMPTY, USED = "0.06 0.08 0.09", "0.29 0.35 0.39", "0.04 0.42 0.29", "0.70 0.15 0.12", "0.89 0.92 0.91", "0.48 0.56 0.54"


def width(text: str, size: float, mono: bool) -> float:
    """Near enough to break lines by: no glyph of Helvetica that is used here is wider on average."""
    return len(text) * size * (0.6 if mono else 0.52)


class Paper:
    def __init__(self, foot: str) -> None:
        self.pages: list[list[str]] = []
        self.foot = foot
        self.turn()

    def turn(self) -> None:
        self.pages.append([])
        self.y = HIGH - EDGE
        number_, self.y = self.y, 30.0
        self.at(EDGE, f"{self.foot}, page {len(self.pages)}", 8, SOFT)
        self.y = number_

    def at(self, x: float, text: str, size: float, colour: str = INK, font: str = "F1") -> None:
        said = text.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").decode("latin-1")
        self.pages[-1].append(f"BT /{font} {size} Tf {colour} rg {x:.1f} {self.y:.1f} Td ({said}) Tj ET")

    def room(self, high: float) -> None:
        if self.y - high < EDGE:
            self.turn()

    def broken(self, text: str, wide: float, size: float, mono: bool = False) -> list[str]:
        most, out, line = max(int(wide / width("x", size, mono)), 4), [], ""
        for word in text.split():
            while len(word) > most:
                if line:
                    out.append(line)
                    line = ""
                out.append(word[:most])
                word = word[most:]
            if line and len(line) + 1 + len(word) > most:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        return [*out, line] if line or not out else out

    def text(self, text: str, size: float = 10, colour: str = INK, font: str = "F1", after: float = 5) -> None:
        for line in self.broken(text, WIDE - 2 * EDGE, size, font == "F3"):
            self.room(size * 1.4)
            self.y -= size * 1.4
            self.at(EDGE, line, size, colour, font)
        self.y -= after

    def head(self, text: str) -> None:
        self.room(60)
        self.y -= 10
        self.text(text, 13, INK, "F2", 4)

    def table(self, rows: list[tuple[object, ...]], shares: tuple[float, ...]) -> None:
        whole = WIDE - 2 * EDGE
        for row in rows:
            cells = [self.broken(number(v) if not isinstance(v, str) else v, whole * s - 8, 9) for v, s in zip(row, shares)]
            high = max(map(len, cells)) * 12.5 + 5
            self.room(high)
            top, x = self.y, EDGE
            for lines, share in zip(cells, shares):
                self.y = top
                for line in lines:
                    self.y -= 12.5
                    self.at(x, line, 9)
                x += whole * share
            self.y = top - high
            self.pages[-1].append(f"0.84 0.87 0.86 RG 0.5 w {EDGE} {self.y:.1f} m {WIDE - EDGE} {self.y:.1f} l S")
        self.y -= 6

    def map(self, name: str, scan: dict | None) -> None:
        if not scan or "map" not in scan:
            return self.text(f"{name}: this job has no picture of it.", 9, SOFT)
        self.room(80)
        self.text(f"{name}: {number(scan['matches'])} listed values in {number(scan['pages_read'])} of {number(scan['pages'])} pages read", 9, INK, after=3)
        used, matches = ([int(n) for n in scan["map"][row].split(",")] for row in ("used", "matches"))
        side = (WIDE - 2 * EDGE) / 64
        for n, (pages, found) in enumerate(zip(used, matches)):
            x, y = EDGE + n % 64 * side, self.y - (n // 64 + 1) * side
            self.pages[-1].append(f"{BAD if found else USED if pages else EMPTY} rg {x:.1f} {y:.1f} {side - 1:.1f} {side - 1:.1f} re f")
        self.y -= -(-len(used) // 64) * side + 6

    def bytes(self, title: str) -> bytes:
        kids = " ".join(f"{6 + 2 * n} 0 R" for n in range(len(self.pages)))
        name = title.encode("ascii", "replace").decode().replace("(", "").replace(")", "")
        things = [
            b"<< /Type /Catalog /Pages 2 0 R /Lang (en) >>",
            f"<< /Type /Pages /Count {len(self.pages)} /Kids [{kids}] >>".encode(),
            *(f"<< /Type /Font /Subtype /Type1 /BaseFont /{f} /Encoding /WinAnsiEncoding >>".encode() for f in ("Helvetica", "Helvetica-Bold", "Courier")),
        ]
        for n, page in enumerate(self.pages):
            drawn = "\n".join(page).encode("latin-1")
            things.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDE} {HIGH}] /Contents {7 + 2 * n} 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> >>".encode())
            things.append(f"<< /Length {len(drawn)} >>\nstream\n".encode() + drawn + b"\nendstream")
        things.append(f"<< /Title ({name}) /Producer (Nobody) >>".encode())
        out, places = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for n, thing in enumerate(things, 1):
            places.append(len(out))
            out += f"{n} 0 obj\n".encode() + thing + b"\nendobj\n"
        at = len(out)
        out += f"xref\n0 {len(things) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{p:010} 00000 n \n".encode() for p in places)
        return bytes(out + f"trailer\n<< /Size {len(things) + 1} /Root 1 0 R /Info {len(things)} 0 R >>\nstartxref\n{at}\n%%EOF\n".encode())


def summary(evidence: dict, said: dict) -> str:
    """What somebody who signs for it has to know, in words."""
    checks = evidence["checks"]
    memory, disks, bug = checks.get("memory") or {}, checks.get("disks") or [], checks.get("bug") or {}
    before = (checks.get("memory_before") or {}).get("matches")
    if not said["release"]:
        return f"This copy may not be used: {'; '.join([*([evidence['why']] if 'why' in evidence else []), *said['why']]) or 'it did not pass'}. Nothing else on these pages changes that."
    left = memory.get("matches", 0) + sum(d.get("matches", 0) for d in disks)
    return (
        f"Before cleaning, listed customer values were found {number(before)} times in the copy's memory. In the finished copy they were found {left} times, in memory and on"
        f" {len(disks)} disk{'s' if len(disks) != 1 else ''}, by a program that shares no search code with the one that cleaned. The bug that the copy was made for is {bug.get('after')}."
        " The production machine was read and not changed."
    )


def page(evidence: dict, said: dict) -> bytes:
    checks, released = evidence["checks"], said["release"]
    title = "Verified: this copy may be used" if released else f"{evidence['result'].capitalize()}: this copy may not be used"
    paper = Paper(f"Nobody, {evidence['job']}")
    paper.text(f"Nobody, {evidence['job']}", 9, SOFT, "F3")
    paper.text(title, 18, GOOD if released else BAD, "F2", 6)
    paper.text(summary(evidence, said))
    paper.text(f"Made {when(evidence['made_at'])}. Valid until {when(evidence['expires_at'])}. This is a view of the signed file: verify that file, not this one.", 9, SOFT)
    paper.head("Memory, before and after cleaning")
    paper.map("Before", checks.get("memory_before"))
    paper.map("Finished copy", checks.get("memory"))
    paper.text("Red: listed values found. Dark: in use, none found. Light: empty.", 8, SOFT)
    app, bug, apart, keys, net = (checks.get(n) or {} for n in ("app", "bug", "separation", "credentials", "network"))
    paper.head("What was tried")
    paper.table(
        [
            ("The app answers after cleaning", app.get("health")),
            ("Processes and open transactions that are still the same ones", app.get("same_processes")),
            ("Indexes the database checked", app.get("indexes_checked")),
            ("The bug, in the source and in the finished copy", f"{bug.get('before')}, {bug.get('after')}"),
            ("Ways out that were tried, and that worked", f"{number(net.get('tried'))}, {number(net.get('reached'))}"),
            ("Credentials of the copy that the source refused", f"{number(keys.get('refused_by_source'))} of {number(evidence['policy'].get('credentials'))}"),
            ("Memory layers that still belong to the source", apart.get("source_layers")),
            ("The source is as it was", {True: "yes", False: "NO"}.get((checks.get("source") or {}).get("unchanged"), "not known")),
        ],
        (0.65, 0.35),
    )
    paper.head("Disks")
    paper.table([("Disk", "Listed values", "Pages read"), *((str(n + 1), number(d.get("matches")), f"{number(d.get('pages_read'))} of {number(d.get('pages'))}") for n, d in enumerate(checks.get("disks") or []))], (0.2, 0.3, 0.5))
    paper.head("What was not checked")
    for one in evidence["not_checked"]:
        paper.text(f"- {one}", 9, after=2)
    paper.head("Time")
    paper.table([(s["stage"], f"{s.get('seconds', 0):.1f} s") for s in evidence["stages"]], (0.7, 0.3))
    paper.head("Where it comes from")
    for what, value in (("artifact", (evidence.get("artifact") or {}).get("point")), ("policy", evidence["policy"].get("digest")), *evidence["software"].get("programs", {}).items()):
        paper.text(f"{what}: {value}", 8, SOFT, "F3", 1)
    return paper.bytes(f"Nobody, {evidence['job']}")
