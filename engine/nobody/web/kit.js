// What every page is built from. Text only ever goes in as text: nothing that came from a server or a person is read as HTML.
export const $ = id => document.getElementById(id);

export function h(tag, props, ...inside) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "value" || k === "checked" || k === "selected") e[k] = v;
    else if (k === "style") for (const [n, x] of Object.entries(v)) e.style.setProperty(n, x);
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...inside.flat(9).filter(x => x || x === "").map(x => (x instanceof Node ? x : String(x))));
  return e;
}

export const num = n => (n === null || n === undefined ? "?" : Number(n).toLocaleString("en"));
export const when = at => { const d = new Date(typeof at === "number" ? at * 1000 : at); return isNaN(d) ? "" : d.toLocaleString("en", { dateStyle: "medium", timeStyle: "short" }); };
export const long = s => (s === undefined || s === null ? "" : s < 90 ? `${s < 10 ? Number(s).toFixed(1) : Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} days`);
export const left = at => { const s = at - Date.now() / 1000; return s > 0 ? `${long(s)} left` : "over"; };

export function say(text, bad) {
  const one = h("div", { class: bad ? "bad" : null }, text);
  $("said").append(one);
  setTimeout(() => one.remove(), bad ? 12000 : 6000);
}

// The token comes behind the #, which no browser sends to a server, and is taken out of the address at once. After a sign-in with the
// organisation's accounts there is none: the browser holds a cookie that no script can read.
export const door = { token: "", me: null, sso: false };
const came = /^#([A-Za-z0-9_-]{20,})$/.exec(location.hash);
if (came) history.replaceState(null, "", "/#/overview");
door.token = (came && came[1]) || sessionStorage.getItem("token") || "";
if (door.token) sessionStorage.setItem("token", door.token);

export async function ask(method, path, body, more) {
  let got;
  try {
    got = await fetch(path.startsWith("/") && !path.startsWith("/v1") && !["/sign-out"].includes(path) ? "/v1" + path : path, { method, headers: { ...(door.token ? { Authorization: "Bearer " + door.token } : {}), "X-Nobody": "1", ...more }, body: body && JSON.stringify(body) });
  } catch {
    throw new Error("The service does not answer. Is `nobody serve` still running?");
  }
  if (got.ok) return got;
  const why = (await got.json().catch(() => ({}))).error || `The service answered ${got.status}`;
  throw Object.assign(new Error(why), { status: got.status });
}
export const get = async path => (await ask("GET", path)).json();
export const send = async (method, path, body, more) => (await ask(method, path, body || {}, more)).json();
/** Undefined instead of an error when it is not there, or not for this person. */
export const maybe = async path => { try { return await get(path); } catch (e) { if ([403, 404, 409].includes(e.status)) return undefined; throw e; } };
export const may = right => !!door.me && door.me.may.includes(right);
export const at = (...parts) => parts.map(encodeURIComponent).join("/");

export async function save(method, path, name, body) {
  const url = URL.createObjectURL(await (await ask(method, path, body)).blob());
  h("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

/** Whether a copy of the library can still be opened. */
export const usable = c => !c.revoked && !c.over;

/** The policy's own scripts, from a signed file's {source: {name: {passed}}, copy: {...}}. One that is missing on a side did not pass there. */
export function ownChecks(told) {
  const source = told?.source || {}, copy = told?.copy || {};
  return [...new Set([...Object.keys(source), ...Object.keys(copy)])].sort().map(name => {
    const sides = [["the source", source[name]], ["the copy", copy[name]]].map(([where, x]) => [where, x?.passed === true]);
    return { name, good: sides.every(x => x[1]), how: sides.map(([where, good]) => `${good ? "passed" : "did not pass"} in ${where}`).join(", ") };
  });
}

/** Does WORK once at a time. The button is not disabled while it waits, as that would take the focus from who uses the keyboard. */
async function once(b, work) {
  if (b.getAttribute("aria-busy")) return;
  b.setAttribute("aria-busy", "true"); b.setAttribute("aria-disabled", "true");
  try { await work(); } catch (e) { say(e.message, true); }
  b.removeAttribute("aria-busy"); b.removeAttribute("aria-disabled");
}

/** For a part that is shown anew: gives back the focus to what stands where it was. */
export function keeping(part, put) {
  const was = document.activeElement, all = () => [...part.querySelectorAll("a, button, input, select, textarea, [tabindex]")];
  const held = part.contains(was) && was !== part, like = e => e.tagName === was.tagName && e.name === was.name && (e.name || e.textContent === was.textContent);
  const nth = held ? all().filter(like).indexOf(was) : -1, at = held ? all().indexOf(was) : -1;
  put();
  if (!held || part.contains(document.activeElement) && document.activeElement !== part) return;
  const now = all();
  (now.filter(like)[nth] || now[Math.min(at, now.length - 1)] || part).focus({ preventScroll: true });
}

/** A button that does something: it waits while it is done, and says why when it fails. */
export function act(what, how, { main, risk, sure: question, plain } = {}) {
  const b = h("button", { type: "button", class: main ? "main" : risk ? "risk" : plain ? "plain" : null }, what);
  b.onclick = async () => {
    if (question && !(await sure(question, what))) return;
    await once(b, () => how(b));
  };
  return b;
}

export function sure(question, what) {
  return new Promise(done => {
    const box = h("dialog", { "aria-label": what }, h("p", null, question), h("div", { class: "row" }));
    const end = yes => { box.close(); box.remove(); done(yes); };
    box.lastChild.append(h("button", { type: "button", class: "main", onclick: () => end(true) }, what), h("button", { type: "button", onclick: () => end(false) }, "Cancel"));
    box.addEventListener("cancel", () => end(false));
    document.body.append(box); box.showModal();
  });
}

/** Fields are {name, label, help, kind, options, value, need, wide}. Empty ones that are not needed are left out of what is sent. */
export function form(fields, what, how) {
  const into = {};
  const f = h("form", { class: "fields" }, fields.filter(Boolean).map(x => {
    const same = { name: x.name, required: x.need, placeholder: x.hint };
    const e = x.kind === "text" ? h("textarea", { ...same, class: x.long ? "long" : null, value: x.value ?? "", spellcheck: "false" })
      : x.kind === "pick" ? h("select", same, [...(x.need ? [] : [["", x.none || "none"]]), ...x.options].map(o => { const [v, t, off] = Array.isArray(o) ? o : [o, o]; return h("option", { value: v, disabled: off, selected: v === x.value }, t); }))
      : x.kind === "tick" ? h("input", { ...same, type: "checkbox", checked: !!x.value })
      : x.kind === "file" ? h("input", { ...same, type: "file" })
      : h("input", { ...same, type: x.kind === "number" ? "number" : x.kind === "secret" ? "password" : x.kind === "email" ? "email" : "text", min: x.kind === "number" ? x.min ?? 0 : null, value: x.value ?? "", autocomplete: "off", pattern: x.kind === "name" ? "[A-Za-z0-9][A-Za-z0-9._\\-]{0,39}" : null, title: x.kind === "name" ? "Letters, digits and . _ -, at most 40" : null });
    into[x.name] = e;
    const help = x.help && h("small", null, x.help);
    return x.kind === "tick" ? h("label", { class: "tick wide" }, e, h("span", null, x.label, help && h("br"), help)) : h("label", { class: x.wide || x.kind === "text" ? "wide" : null }, x.label, e, help);
  }), h("div", { class: "end row" }, h("button", { class: "main" }, what)));
  f.addEventListener("submit", async e => {
    e.preventDefault();
    const b = f.querySelector(".end .main"), told = {};
    for (const x of fields.filter(Boolean)) {
      const v = x.kind === "tick" ? into[x.name].checked : x.kind === "file" ? into[x.name].files[0] : into[x.name].value.trim();
      if (v !== "" && v !== undefined && v !== false) told[x.name] = x.kind === "number" ? Number(v) : x.kind === "names" ? v.split(/[\s,]+/) : x.kind === "text" ? into[x.name].value : v;
    }
    await once(b, () => how(told, f));
  });
  return f;
}

/** Columns are [title, row => what is shown, "n" for numbers]. */
export function table(columns, rows, none) {
  if (!rows.length) return h("div", { class: "empty" }, h("p", null, none || "Nothing yet."));
  return h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Table" }, h("table", null, h("thead", null, h("tr", null, columns.map(c => h("th", { class: c[2], scope: "col" }, c[0])))), h("tbody", null, rows.map(r => h("tr", null, columns.map(c => h("td", { class: c[2] }, c[1](r))))))));
}
export const facts = list => h("dl", { class: "facts" }, list.filter(x => x && x[1] !== undefined && x[1] !== null && x[1] !== "").map(([k, v]) => [h("dt", null, k), h("dd", null, v)]));
export const sums = list => h("div", { class: "sums" }, list.filter(Boolean).map(([n, what, kind]) => h("div", null, h("b", { class: kind }, n), h("span", null, what))));
export const top = (title, words, ...does) => h("div", { class: "top" }, h("div", null, h("h1", null, title), words && h("p", null, words)), does.length ? h("div", { class: "row" }, does) : null);
export const empty = (words, ...more) => h("div", { class: "empty" }, h("p", null, words), more.length ? h("div", { class: "row" }, more) : null);
export const go = (to, what, kind) => h("a", { href: "#/" + to, class: kind }, what);
export const mono = x => h("span", { class: "mono" }, x);
export const state = (word, kind) => h("span", { class: "state " + (kind || "soft") }, word);
export const bar = (part, whole) => h("div", { class: "bar" + (part > whole * 0.9 ? " near" : ""), role: "img", "aria-label": `${num(part)} of ${num(whole)}` }, h("i", { style: { width: `${Math.min(100, (100 * part) / (whole || 1))}%` } }));

const WORDS = { verified: ["Verified", "good"], refused: ["Refused", "bad"], inconclusive: ["Inconclusive", "bad"], interrupted: ["Interrupted", "bad"], running: ["Running", "wait"], waiting: ["Waiting its turn", "soft"], opened: ["Open", "good"], closed: ["Closed", "soft"], looked: ["Finished", "soft"] };
export const live = j => j.what === "make" && j.released && !j.removed && !j.revoked;
export const waits = j => live(j) && j.approval && !(j.approved_by || []).length;
export function stateOf(j) {
  if (j.revoked) return state("Revoked", "bad");
  if (j.removed) return state("Removed");
  if (waits(j)) return state("Needs approval", "wait");
  if (j.result === "verified" && !j.released) return state("Not released", "bad");
  return state(...(WORDS[j.result] || [j.result || "Unknown", "bad"]));
}
