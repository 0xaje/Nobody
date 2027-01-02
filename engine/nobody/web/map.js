// A machine's memory, page by page. Each square is one page or many; a click goes closer until it is one.
import { h, num, facts } from "./kit.js";

const PAGE = 4096;
const hex = page => "0x" + (page * PAGE).toString(16);
const size = pages => (pages * PAGE >= 1 << 30 ? `${(pages * PAGE / (1 << 30)).toFixed(1)} GiB` : pages * PAGE >= 1 << 20 ? `${Math.round(pages * PAGE / (1 << 20))} MiB` : `${(pages * PAGE) / 1024} KiB`);
const colour = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const numbers = text => text.split(",").map(Number);

/** One side of the picture from the page lists that a job keeps beside its journal. */
export function fine(one) {
  const owners = [];
  for (const p of one.places?.processes || []) for (const [kind, runs] of Object.entries(p.pages)) owners.push({ who: p.program || "a program", pid: p.pid, kind, runs });
  for (const [kind, runs] of Object.entries(one.places?.kernel || {})) owners.push({ who: "the kernel", kind, runs });
  return { ...one, used: one.pages_used || [], matched: one.pages_matched || [], owners };
}
/** And from the signed file, which has the same picture in 512 parts. */
export function coarse(check) {
  const per = Math.ceil(check.pages / check.map.parts), turn = (row, much) => numbers(row).flatMap((n, i) => (n ? [much ? [i * per, n] : [i * per, n]] : []));
  return { ...check, per, used: turn(check.map.used), matched: turn(check.map.matches), owners: [] };
}

function draw(canvas, side, view, mark, only, other) {
  const wide = canvas.clientWidth || 800, gap = 1, cols = Math.max(32, Math.min(128, Math.floor(wide / 9))), edge = wide / cols;
  const span = side.per || Math.max(1, Math.ceil((view.to - view.from) / (cols * (view.rows || 32)))), count = Math.ceil((view.to - view.from) / span), rows = Math.ceil(count / cols);
  const used = new Float64Array(count), found = new Float64Array(count), was = new Float64Array(count), own = new Uint8Array(count);
  const spread = (runs, into) => { for (const [from, n] of runs) { const a = Math.max(from, view.from), b = Math.min(from + n, view.to); for (let i = Math.floor((a - view.from) / span); a < b && i <= (b - 1 - view.from) / span; i++) into[i] += Math.min(b, view.from + (i + 1) * span) - Math.max(a, view.from + i * span); } };
  const put = (list, into) => { for (const [page, n] of list) if (page >= view.from && page < view.to) into[Math.floor((page - view.from) / span)] += n; };
  if (side.per) put(side.used, used); else spread(side.used, used);
  put(side.matched, found);
  if (other) put(other.matched, was);
  if (only) for (const o of side.owners) if (only(o)) { const t = new Float64Array(count); spread(o.runs, t); t.forEach((n, i) => { if (n) own[i] = 1; }); }
  const dots = devicePixelRatio || 1;
  canvas.width = wide * dots; canvas.height = rows * edge * dots; canvas.style.height = rows * edge + "px";
  const c = canvas.getContext("2d"); c.scale(dots, dots);
  const ink = { used: colour("--used"), empty: colour("--empty"), found: colour("--found"), owned: colour("--owned"), ink: colour("--ink") };
  for (let i = 0; i < count; i++) {
    const x = (i % cols) * edge, y = Math.floor(i / cols) * edge;
    c.globalAlpha = only && !own[i] ? 0.28 : 1;
    c.fillStyle = found[i] ? ink.found : used[i] ? (only && own[i] ? ink.owned : ink.used) : ink.empty;
    c.fillRect(x, y, edge - gap, edge - gap);
    // By shape too, for who does not tell the colours apart: values have a notch, and where they were, a ring.
    if (found[i] && edge > 5) { c.fillStyle = ink.ink; c.fillRect(x + edge / 2 - 1.5, y + edge / 2 - 1.5, 2, 2); }
    else if (was[i]) { c.strokeStyle = ink.found; c.lineWidth = 1.5; c.strokeRect(x + 1, y + 1, edge - gap - 2, edge - gap - 2); }
  }
  c.globalAlpha = 1;
  if (mark !== null && mark < count) { c.strokeStyle = ink.ink; c.lineWidth = 2; c.strokeRect((mark % cols) * edge, Math.floor(mark / cols) * edge, edge - gap, edge - gap); }
  return { cols, edge, span, count, used, found, was };
}

export const key = was => h("p", { class: "key" }, [["--found", "holds listed values"], ["--used", "in use, none found"], ["--empty", "empty"], was && ["--owned", "of what you chose"]].filter(Boolean).map(([c, w]) => h("span", { style: { "--c": `var(${c})` } }, w)));

/** A picture that only shows, such as for a disk. */
export function still(side, title) {
  const canvas = h("canvas", { role: "img", "aria-label": title });
  const now = () => draw(canvas, side, { from: 0, to: side.pages, rows: 8 }, null);
  new ResizeObserver(now).observe(canvas);
  addEventListener("theme", now);
  return canvas;
}

export function inspector(sides, live) {
  let which = sides.before ? "before" : "after", view = { from: 0, to: sides[which].pages }, mark = 0, drawn, only = null, steps = [];
  const canvas = h("canvas", { tabindex: "0", role: "application", "aria-label": "Map of memory. Arrow keys move, Enter goes closer, Backspace goes back.", "aria-describedby": "about" });
  const about = h("div", { class: "about", id: "about", "aria-live": "polite" }), where = h("p", { class: "mono soft" });
  const side = () => sides[which], names = [...new Set(Object.values(sides).flatMap(s => (s.owners || []).map(o => o.who)))].sort();
  const paint = () => {
    drawn = draw(canvas, side(), view, mark, only && (o => o.who === only), which === "after" ? sides.before : null);
    where.textContent = `${hex(view.from)} to ${hex(view.to)}, one square is ${drawn.span === 1 ? "one page of 4 KiB" : size(drawn.span)}`;
    back.disabled = !steps.length; tell();
  };
  const tell = () => {
    const from = view.from + mark * drawn.span, to = Math.min(view.to, from + drawn.span), s = side();
    const mine = s.owners.flatMap(o => { let n = 0; for (const [a, c] of o.runs) { n += Math.max(0, Math.min(to, a + c) - Math.max(from, a)); } return n ? [{ ...o, n }] : []; }).sort((a, b) => b.n - a.n);
    about.replaceChildren(h("h3", null, drawn.span === 1 ? `Page ${num(from)}` : `Pages ${num(from)} to ${num(to - 1)}`), facts([
      ["Address", h("span", { class: "mono" }, hex(from))],
      ["In use", drawn.used[mark] ? (drawn.span === 1 ? "yes" : `${num(drawn.used[mark])} of ${num(to - from)} pages`) : "no"],
      ["Listed values that begin here", num(drawn.found[mark])],
      which === "after" && drawn.was[mark] ? ["Before cleaning", num(drawn.was[mark])] : null,
      ["Belongs to", mine.length ? mine.slice(0, 7).map(o => h("div", null, `${o.who}${o.pid ? ` (${o.pid})` : ""}: ${o.kind}`)) : s.per ? "not in the signed file" : s.owners.length ? "no program: free, or the kernel's own" : "not known for this side"],
    ]));
  };
  const closer = i => { if (drawn.span === 1 || side().per) return; steps.push([view, mark]); const need = drawn.cols * 32, span = drawn.span, mid = view.from + (i + 0.5) * span, width = Math.max(need, Math.min(view.to - view.from, Math.ceil((view.to - view.from) / 16))); const from = Math.max(0, Math.min(side().pages - width, Math.floor(mid - width / 2))); view = { from, to: Math.min(side().pages, from + width) }; mark = Math.floor((mid - from) / Math.max(1, Math.ceil(width / need))); paint(); };
  const out = () => { const last = steps.pop(); if (last) { [view, mark] = last; paint(); } };
  const spot = e => { const b = canvas.getBoundingClientRect(); return Math.min(drawn.count - 1, Math.floor((e.clientY - b.top) / drawn.edge) * drawn.cols + Math.min(drawn.cols - 1, Math.floor((e.clientX - b.left) / drawn.edge))); };
  canvas.onpointermove = e => { const i = spot(e); if (i !== mark && i >= 0) { mark = i; paint(); } };
  canvas.onclick = e => closer(spot(e));
  canvas.onkeydown = e => {
    const by = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: drawn.cols, ArrowUp: -drawn.cols }[e.key];
    if (by) { mark = Math.max(0, Math.min(drawn.count - 1, mark + by)); paint(); }
    else if (e.key === "Enter" || e.key === "+") closer(mark);
    else if (e.key === "Backspace" || e.key === "-") out();
    else return;
    e.preventDefault();
  };
  const back = h("button", { type: "button", onclick: out }, "Go back out");
  const picks = Object.keys(sides).map(w => h("button", { type: "button", "aria-pressed": String(w === which), onclick: () => { which = w; picks.forEach((b, i) => b.setAttribute("aria-pressed", String(Object.keys(sides)[i] === w))); paint(); } }, w === "before" ? "Before cleaning" : "Finished copy"));
  const next = h("button", { type: "button", onclick: () => {
    const list = side().matched.map(m => m[0]).sort((a, b) => a - b), here = view.from + mark * drawn.span, to = list.find(p => p >= here + drawn.span) ?? list[0];
    if (to === undefined) return;
    if (to < view.from || to >= view.to) { steps.push([view, mark]); view = { from: 0, to: side().pages }; paint(); }
    mark = Math.floor((to - view.from) / drawn.span); paint();
  } }, "Next page with values");
  const filter = names.length ? h("label", null, "Show what belongs to", h("select", { onchange: e => { only = e.target.value || null; paint(); } }, h("option", { value: "" }, "everything"), names.map(n => h("option", null, n)))) : null;
  new ResizeObserver(() => canvas.clientWidth && paint()).observe(canvas);
  const again = () => canvas.isConnected && paint();
  addEventListener("theme", again); live?.end(() => removeEventListener("theme", again));
  return h("div", null, h("div", { class: "row" }, picks, back, next, filter), key(names.length), h("div", { class: "field" }, h("div", null, canvas, where), about));
}

/** Who held the values before cleaning: pages with values, by program. A page that two share counts for both. */
export function holders(one) {
  const pages = one.matched.map(m => m[0]).sort((a, b) => a - b), many = new Map(one.matched), out = new Map();
  const first = n => { let a = 0, b = pages.length; while (a < b) { const m = (a + b) >> 1; if (pages[m] < n) a = m + 1; else b = m; } return a; };
  for (const o of one.owners) for (const [from, n] of o.runs) for (let i = first(from); i < pages.length && pages[i] < from + n; i++) {
    const k = `${o.who}\0${o.kind}`, r = out.get(k) || { who: o.who, kind: o.kind, pages: new Set(), values: 0 };
    if (!r.pages.has(pages[i])) { r.pages.add(pages[i]); r.values += many.get(pages[i]); }
    out.set(k, r);
  }
  return [...out.values()].map(r => ({ ...r, pages: r.pages.size })).sort((a, b) => b.values - a.values);
}
