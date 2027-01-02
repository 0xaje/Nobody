// The pages. Each is given what follows its name in the address, and answers what to show. Everything on them comes from the API.
import { act, ask, at, bar, door, empty, facts, form, get, go, h, left, live as there, long, may, maybe, mono, num, ownChecks, save, say, send, state, stateOf, sums, table, top, usable, waits, when } from "./kit.js";
import { coarse, fine, holders, inspector, key, still } from "./map.js";

const job = j => go(at("live", j), mono(j));
const ago = t => (t ? when(t) : "never");
const list = x => (x && x.length ? x.join(", ") : "none");
const stageOf = (j, name) => (j.stages || []).find(s => s.stage === name) || {};
const made = async () => (await get("/jobs")).jobs.filter(j => j.what === "make");

/** A page about one job: the newest that has what it needs, unless another is chosen. */
const about = (path, title, words, build) => async (args, live) => {
  const every = (await made()).filter(j => j.proof);
  const one = args[0] ? every.find(j => j.job === args[0]) || (await get(`/jobs/${at(args[0])}`)) : every[0];
  if (!one) return [top(title, words), empty("No job has a signed file yet.", may("make") && go("create", "Make a copy", "button main"))];
  const pick = h("label", null, "Job", h("select", { onchange: e => { location.hash = `#/${path}/${e.target.value}`; } }, every.map(j => h("option", { value: j.job, selected: j.job === one.job }, `${j.source}, ${when(j.began)}`))));
  const tabs = h("nav", { class: "tabs", "aria-label": "About this job" }, [["live", "Steps"], ["memory", "Memory"], ["storage", "Storage"], ["database", "Database"], ["state", "State"], ["bug", "Bug"], ["verify", "Verification"]].map(([p, w]) => h("a", { href: `#/${p}/${one.job}`, "aria-current": p === path ? "page" : null }, w)));
  return [top(title, words, pick), tabs, ...(await build(one, live))];
};
const signed = async j => (await get(`/jobs/${at(j.job)}/evidence`)).evidence;

// Start

export async function landing() {
  const one = await (await fetch("/example.json")).json(), into = h("div");
  const sides = { before: coarse(one.before), after: coarse(one.after) };
  into.append(inspector(sides));
  return [
    h("div", { class: "hero" },
      h("h1", null, "The bug came with us.", h("br"), "The customers didn’t."),
      h("p", { class: "lead" }, "Nobody turns a running production machine into a separate working copy. The copy still has the real bug, the open transactions and the programs that were running. The customers listed in your policy are gone from its memory and its disks, and a second program checks that from outside."),
      h("div", { class: "row" }, go("overview", door.me ? "Go to the overview" : "Sign in", "button main"), go("docs", "How it works", "button"))),
    h("h2", null, "A real machine’s memory, before and after"),
    h("p", { class: "soft" }, `Job ${one.job}, ${when(one.made_at)}, an example shop with invented customers. ${num(one.before.matches)} listed values were found in ${num(one.before.pages)} pages before cleaning, ${num(one.after.matches)} in the finished copy. ${one.processes} of its processes and open transactions are still the same ones. The signed file is in the repository, at ${one.file}.`),
    into,
    h("h2", null, "What happens"),
    h("div", { class: "say" }, [
      ["The machine is copied while it runs", "virtax copies its memory and disks in under a second. The original is only read."],
      ["The copy is cut off", "It gets no way out, and every way is tried. Only then is anything in it changed."],
      ["Listed values are replaced where they lie", "In the memory of running programs, in files, in old database rows, in freed memory and unused disk space."],
      ["Another program looks for them", "It shares no search code with the cleaner and reads every page from outside the machine."],
      ["The bug is tried again", "A copy that lost the bug is of no use, so it is refused."],
      ["A signed file says what was checked", "It names one exact copy, and says what was not checked as well."],
    ].map(([t, w]) => h("div", null, h("h3", null, t), h("p", { class: "soft" }, w)))),
  ];
}

export async function overview() {
  const [jobs, copies, past] = await Promise.all([get("/jobs"), get("/copies"), maybe("/history")]);
  const mine = jobs.jobs.filter(j => j.what === "make"), now = mine.filter(j => ["running", "waiting"].includes(j.result)), need = mine.filter(waits), bad = mine.filter(j => ["refused", "inconclusive", "interrupted"].includes(j.result)).slice(0, 5);
  const rows = past?.history || [], good = rows.filter(r => r.result === "verified");
  return [
    top("Overview", "What is ready, what is running and what needs somebody.", may("make") && go("create", "Make a copy", "button main")),
    !mine.length && empty("Nothing was made here yet.", go("welcome", "Set it up, step by step", "button main")),
    mine.length && sums([[num(copies.copies.filter(usable).length), "copies that can be used now"], [`${num(good.length)} of ${num(rows.length)}`, "finished jobs were verified"], [num(good.reduce((n, r) => n + (r.before || 0), 0)), "customer values found before cleaning, in all verified jobs"], [num(good.reduce((n, r) => n + (r.after || 0), 0)), "found in the finished copies", "good"]]),
    now.length && [h("h2", null, "Running"), jobTable(now)],
    need.length && [h("h2", null, "Waiting for approval"), jobTable(need)],
    bad.length && [h("h2", null, "Not released"), jobTable(bad)],
    mine.length && [h("h2", null, "Newest jobs"), jobTable(mine.slice(0, 8)), h("p", null, go("evidence", "All jobs and their signed files"))],
  ];
}
const jobTable = jobs => table([["Job", j => job(j.job)], ["Machine", j => j.source || "?"], ["State", j => stateOf(j)], ["Began", j => ago(j.began)], ["By", j => j.person || ""], ["Why", j => j.why || ""]], jobs);

// Environments

const envFields = (policies, one = {}) => [
  { name: "source", label: "Machine", kind: "name", value: one.source, help: "Its name in virtax. The same as the environment’s unless given" },
  { name: "stage", label: "Kind", kind: "pick", options: ["production", "staging", "development", "test"], value: one.stage || "production", need: true },
  { name: "project", label: "Project", kind: "name", value: one.project }, { name: "owner", label: "Who takes care of it", kind: "name", value: one.owner },
  { name: "policy", label: "Privacy policy", kind: "pick", options: policies.filter(p => !p.wrong).map(p => p.name), value: one.policy ? one.policy.split("/").pop().replace(/\.yaml$/, "") : "" },
  { name: "notes", label: "Notes", wide: true, value: one.notes },
];
export async function environments(_, live) {
  const [{ environments: every }, { policies }] = await Promise.all([get("/environments"), get("/policies")]), found = h("div");
  return [
    top("Environments", "The machines that Nobody knows of. Adding one changes nothing on the machine.", may("make") && act("Look for machines", async () => {
      const { machines } = await get("/machines");
      found.replaceChildren(h("h2", null, "What virtax runs here"), table([["Machine", m => m.source], ["Processors", m => num(m.cpus), "n"], ["Memory", m => `${num(m.memory)} MiB`, "n"], ["Disks", m => list(m.disks)], ["", m => (m.known ? "known" : act("Add it", async () => { await send("POST", "/environments", { name: m.source }); say(`Added ${m.source}.`); live.again(); }))]], machines, "virtax runs no machines here."));
    })),
    table([["Name", e => go(at("environments", e.name), e.name)], ["Kind", e => e.stage], ["Project", e => e.project || ""], ["Owner", e => e.owner || ""], ["Holds data in", e => (e.last ? list(e.last.stores) : "not looked yet")], ["Policy", e => (e.policy ? e.policy.split("/").pop() : "none")]], every, "No environments yet. Look for machines, or add one below."),
    found,
    may("make") && [h("h2", null, "Add one"), form([{ name: "name", label: "Name", kind: "name", need: true }, ...envFields(policies)], "Add", async t => { await send("POST", "/environments", t); say(`Added ${t.name}.`); live.again(); })],
  ];
}
export async function environment([name], live) {
  const [e, { policies }, jobs] = await Promise.all([get(`/environments/${at(name)}`), get("/policies"), made()]), last = e.seen.at(-1);
  return [
    top(e.name, `${e.stage}, the machine ${e.source}`, may("make") && act("Ask the machine now", async () => { await send("POST", `/environments/${at(name)}/look`); live.again(); }, { main: true }), may("make") && act("Forget it", async () => { await send("DELETE", `/environments/${at(name)}`); location.hash = "#/environments"; }, { risk: true, sure: "Forget this environment? The machine itself is not touched." })),
    facts([["The app says", e.health ? (e.health.health === "failed" ? state("Its check failed", "bad") : e.health.health || e.health.why) : "not asked yet"], ["Asked", e.health && when(e.health.at)], ["Project", e.project], ["Owner", e.owner], ["Notes", e.notes]]),
    last && [h("h2", null, "As it was last seen"), facts([["Processors", num(last.cpus)], ["Memory", `${num(last.memory)} MiB`], ["Disks", list(last.disks)], ["Networks", list(last.networks)], ["Holds data in", list(last.stores)], ["Not supported", last.not_supported?.length ? h("span", { class: "bad" }, `${list(last.not_supported)}: a copy of it cannot be cleaned yet`) : null], ["Programs", mono(list(last.programs))]])],
    h("h2", null, "Copies made from it"), jobTable(jobs.filter(j => j.source === e.source)),
    h("h2", null, "Kept as it was"), captureTable(e.captures, live),
    h("h2", null, "How it changed"), table([["When", s => when(s.at)], ["Processors", s => num(s.cpus), "n"], ["Memory", s => `${num(s.memory)} MiB`, "n"], ["Data in", s => list(s.stores)], ["Configuration", s => mono(s.configuration.slice(0, 16))]], [...e.seen].reverse(), "It was not looked at yet."),
    may("make") && [h("h2", null, "Change what is known of it"), form(envFields(policies, e), "Save", async t => { await send("PUT", `/environments/${at(name)}`, t); say("Saved."); live.again(); })],
  ];
}
const captureTable = (every, live) => table([["Name", c => c.name], ["Machine", c => c.source], ["Kept", c => when(c.at)], ["Took", c => long(c.seconds), "n"], ["Memory", c => `${num(c.memory)} MiB`, "n"], ["Until", c => left(c.until)], ["Used by", c => (c.jobs.length ? c.jobs.map(j => [job(j), " "]) : "no job")], ["", c => may("make") && h("div", { class: "row" }, act("Check", async () => { await send("POST", `/captures/${at(c.name)}/check`); say(`${c.name} is whole.`); }), act("Remove", async () => { await send("DELETE", `/captures/${at(c.name)}`); live.again(); }, { risk: true, sure: `Remove the capture ${c.name}?` }))]], every, "Nothing is kept.");
export async function captures(_, live) {
  const { captures: every } = await get("/captures");
  return [
    top("Capture history", "Machines kept as they were at one moment, sealed. They hold customer data, so nobody can open one: only a job can use it."),
    captureTable(every, live),
    may("make") && [h("h2", null, "Keep a machine as it is now"), form([{ name: "name", label: "Name", kind: "name", need: true }, { name: "source", label: "Machine", kind: "name", need: true }, { name: "hours", label: "Hours to keep it", kind: "number", value: 24, min: 1, help: "At most 168" }], "Keep it", async t => { await send("POST", "/captures", t); say(`Kept ${t.name}.`); live.again(); })],
  ];
}

// Sanitisation

export async function create([chosen]) {
  const [{ policies }, kept] = await Promise.all([get("/policies"), maybe("/captures")]), right = policies.filter(p => !p.wrong && !p.breaks?.length), before = h("div");
  if (!may("make")) return [top("Make a copy"), empty(`Your role, ${door.me.role}, cannot make copies. An operator can.`)];
  if (!policies.length) return [top("Make a copy"), empty("There is no policy yet. A policy says which machine is copied, and which values must not be in the copy.", go("policies", "Write a policy", "button main"))];
  const f = form([
    { name: "policy", label: "Policy", kind: "pick", need: true, value: chosen, options: policies.map(p => [p.name, p.wrong ? `${p.name}: ${p.wrong}` : p.breaks?.length ? `${p.name}: breaks a rule of the organisation` : `${p.source}, by ${p.name}`, !right.includes(p)]), help: "It names the machine, the customer fields and the bug’s check" },
    { name: "capture", label: "From", kind: "pick", none: "the machine as it is now", options: (kept?.captures || []).map(c => [c.name, `${c.name}, kept ${when(c.at)}`]) },
    { name: "name", label: "Name of the copy", kind: "name", help: "To find it by. Not needed" },
    { name: "wait", label: "Wait its turn when another job is running", kind: "tick", value: true },
  ], "Make the copy", async t => { const { job: id } = await send("POST", "/jobs", t, { "Idempotency-Key": crypto.randomUUID() }); location.hash = `#/live/${id}`; });
  const look = act("Look for values that the policy does not list", async () => {
    say("Looking through a throwaway copy. This takes about half a minute.");
    const r = await send("POST", `/policies/${at(f.elements.policy.value)}/detect`);
    before.replaceChildren(h("h2", null, "What was found"), h("p", { class: "soft" }, "Names of places and how many, never a value."), h("pre", null, JSON.stringify(r, null, 2)));
  });
  return [top("Make a copy", "The machine is only read. It takes about two minutes, and you can watch every step."), f, h("h2", null, "Not sure the policy is complete?"), h("p", null, "Nobody can look first. It reads a throwaway copy and lists columns, files and logs that look personal and that the policy does not name."), look, before];
}

const PARTS = [["Capture", ["capture"]], ["Quarantine", ["seal"]], ["Discovery", ["inventory", "before cleaning"]], ["Memory and database", ["clean", "test the app", "freeze"]], ["Independence", ["separate memory", "separate disks", "start apart"]], ["Independent check", ["check the record", "check memory", "check disks"]], ["Bug", ["test the bug"]], ["Release", ["take the artifact's digests", "look at the source again"]]];
const WHAT = {
  capture: "copies the machine while it runs", inventory: "reads which values must go, from a fork that is thrown away", seal: "takes every way out from the copy, and tries them", "before cleaning": "counts the values in its memory", clean: "replaces them in memory, files and the database, and clears what is free",
  "test the app": "asks the app and its database whether they are well", freeze: "keeps the cleaned copy", "separate memory": "writes its memory anew, apart from the source’s", "separate disks": "writes its disks anew", "start apart": "starts it from its own memory and disks", "check the record": "looks in virtax’s own record of it",
  "check memory": "the other program reads every page of memory", "check disks": "and of every disk", "test the bug": "the bug’s check, in the finished copy", "take the artifact's digests": "so that exactly this copy is released", "look at the source again": "whether the original is as it was",
};
function result(s) {
  const m = s.memory, out = [];
  if (m?.matches !== undefined) out.push(`${num(m.matches)} listed values in ${num(m.pages_read)} of ${num(m.pages)} pages`);
  if (s.disks?.[0]?.pages_read !== undefined) out.push(`${num(s.disks.reduce((n, d) => n + d.matches, 0))} listed values in ${num(s.disks.reduce((n, d) => n + d.pages_read, 0))} pages of ${s.disks.length} disk${s.disks.length > 1 ? "s" : ""}`);
  if (s.values) out.push(`${num(Object.values(s.values).reduce((a, b) => a + b, 0))} values to replace, from ${Object.keys(s.values).length} places`);
  if (s.tried) out.push(`tried ${list(s.tried)}: none could be reached`);
  if (s.replaced) out.push(`${num(s.replaced.memory_changed)} places in the memory of ${num(s.replaced.processes)} programs, ${num(s.replaced.file_places_changed)} in files`);
  if (s.health) out.push(s.health);
  if (s.same_processes) out.push(`${num(s.same_processes)} processes and open transactions are the same ones`);
  if (s.bug) out.push(`the bug is ${s.bug}`);
  if (s.source_layers !== undefined) out.push(`${num(s.source_layers)} layers still belong to the source`);
  if (s.unchanged !== undefined) out.push(s.unchanged ? "it is as it was" : "it CHANGED");
  return out.join(". ");
}
export async function live([id], live) {
  if (!id) {
    const every = await made(), now = every.find(j => j.result === "running") || every[0];
    if (!now) return [top("Live pipeline"), empty("No job has run yet.", may("make") && go("create", "Make a copy", "button main"))];
    id = now.job;
  }
  const head = h("div"), body = h("div"), tabs = h("div");
  let last = "", ended = null;
  const show = async () => {
    const j = await get(`/jobs/${at(id)}`), now = JSON.stringify(j);
    if (now === last) return;
    last = now; ended = !["running", "waiting"].includes(j.result);
    const before = stageOf(j, "before cleaning").memory, after = stageOf(j, "check memory").memory, disks = stageOf(j, "check disks").disks, bug = stageOf(j, "test the bug").bug, apart = stageOf(j, "start apart").source_layers, sealed = stageOf(j, "seal"), total = (j.stages || []).reduce((n, s) => n + (s.seconds || 0), 0);
    const kept = document.activeElement?.closest?.("#does") && document.activeElement.textContent;
    const does = h("div", { class: "row", id: "does" },
      j.proof && go(at("verify", j.job), "Look at the evidence", "button main"),
      waits(j) && may("approve") && act("Approve", async () => { const a = await send("POST", `/jobs/${j.job}/approve`); say(`Approved by ${a.person}.`); last = ""; await show(); }, { main: true }),
      there(j) && may("work") && go(at("workspaces", "new", j.job), "Open a workspace", "button"),
      there(j) && may("open") && act("Open the copy", async () => { say("Reading the whole copy again first. This takes about half a minute."); const o = await send("POST", `/jobs/${j.job}/open`); say(`Open, with no way out: ${o.opened}`); }),
      there(j) && may("revoke") && act("Revoke", async () => { await send("POST", `/jobs/${j.job}/revoke`); last = ""; await show(); }, { risk: true, sure: "This copy can then never be opened again. Revoke it?" }),
      j.what === "open" && j.result === "opened" && may("open") && act("Close and remove", async () => { await send("POST", `/jobs/${j.job}/close`); last = ""; await show(); }),
      j.what === "make" && !ended && may("make") && act("Stop", async () => { await send("DELETE", `/jobs/${j.job}`); last = ""; await show(); }, { risk: true, sure: "Stop this job and remove what it made?" }));
    head.replaceChildren(top(j.source || "Opening a copy", h("span", null, mono(j.job), j.began ? `, began ${when(j.began)}` : "", j.person ? `, by ${j.person}` : ""), does));
    if (kept) [...does.children].find(b => b.textContent === kept)?.focus({ preventScroll: true });
    if (j.proof && !tabs.firstChild) tabs.append(h("nav", { class: "tabs", "aria-label": "About this job" }, [["live", "Steps"], ["memory", "Memory"], ["storage", "Storage"], ["database", "Database"], ["state", "State"], ["bug", "Bug"], ["verify", "Verification"]].map(([p, w]) => h("a", { href: `#/${p}/${j.job}`, "aria-current": p === "live" ? "page" : null }, w))));
    const steps = j.stages || [];
    body.replaceChildren(...[
      h("p", null, stateOf(j), total ? h("span", { class: "soft" }, `  ${long(total)} of work`) : null), j.why && h("div", { class: "error" }, h("p", null, j.why)),
      before && sums([[num(before.matches), "listed values in memory before"], [after ? num(after.matches) : "…", "after, checked from outside", after && (after.matches ? "bad" : "good")], [disks ? num(disks.reduce((n, d) => n + d.matches, 0)) : "…", "on disk after", disks && "good"], [bug || "…", "the bug, in the copy", bug === "present" && "good"]]),
      j.what === "make" && facts([["Capture", stageOf(j, "capture").state === "done" ? `done in ${long(stageOf(j, "capture").seconds)}` : "not yet"], ["Quarantine", sealed.state === "done" ? "sealed, and every way out was tried" : "not yet"], ["Independent of the source’s storage", apart === undefined ? "not yet" : apart === 0 ? "yes" : "NO"], ["Application", stageOf(j, "test the bug").health || stageOf(j, "test the app").health || "not asked yet"], ["Decision", ended ? (j.released ? "released" : "nothing was released") : "not yet"]]),
      j.what === "make" ? PARTS.map(([part, names]) => [h("h2", null, part), h("ol", { class: "steps" }, names.map(n => { const s = steps.find(x => x.stage === n) || { stage: n, state: "" }; return h("li", { class: s.state }, h("i", { "aria-hidden": "true" }), h("div", null, h("strong", null, n), h("span", { class: "soft" }, `: ${WHAT[n]}`), s.state === "done" || s.state === "failed" ? h("p", null, s.why || result(s)) : s.state === "running" ? h("p", null, "working") : null), h("time", null, s.seconds !== undefined ? long(s.seconds) : s.state ? "" : ended ? "not reached" : "")); }))])
        : table([["Step", s => s.stage], ["State", s => state(s.state, s.state === "done" ? "good" : s.state === "failed" ? "bad" : "wait")], ["Time", s => long(s.seconds), "n"]], steps),
      steps.filter(s => !(s.stage in WHAT)).length && j.what === "make" ? [h("h2", null, "Other steps"), table([["Step", s => s.stage], ["State", s => s.state], ["Result", s => s.why || result(s)], ["Time", s => long(s.seconds), "n"]], steps.filter(s => !(s.stage in WHAT)))] : null,
    ].flat(9).filter(Boolean));
  };
  await show();
  live.every(1500, async () => { if (!ended) await show(); });
  return [head, tabs, body];
}

const scan = m => facts([["Program", `${m.tool} ${m.version}, which shares no search code with the cleaner`], ["Result", state(m.result, m.result === "clean" ? "good" : "bad")], ["Why", m.why?.join("; ")], ["Pages read", `${num(m.pages_read)} of ${num(m.pages)}`], ["Could not be read", num(m.pages_failed)], ["Empty", num(m.pages_zero)], ["Values looked for", num(m.values)], ["Too short to look for", num(m.values_too_short)], ["Found, by form", Object.keys(m.matches_by_form || {}).length ? Object.entries(m.matches_by_form).map(([k, n]) => `${k}: ${num(n)}`).join(", ") : "none"], ["Time", long(m.seconds)], ["Digest of what was read", mono(m.digest)]]);
const cross = m => facts([["Address spaces that were walked", num(m.address_spaces)], ["Pages that they map", num(m.pages_mapped)], ["Values that may lie across two pages, unresolved", h("span", { class: m.splits_unresolved ? "bad" : "good" }, num(m.splits_unresolved))], ["Faint ones, with too little of a value to tell", num(m.splits_faint)]]);
export const memory = about("memory", "Memory inspector", "Every page of the machine’s memory. No value is shown, only where one was.", async (j, live) => {
  const [e, map] = await Promise.all([signed(j), maybe(`/jobs/${j.job}/map`)]), c = e.checks, sides = {};
  for (const [side, one] of [["before", c.memory_before], ["after", c.memory]]) if (map?.[side]) sides[side] = fine(map[side]); else if (one?.map) sides[side] = coarse(one);
  const who = sides.before?.owners.length ? holders(sides.before) : [];
  return [
    sums([[num(c.memory_before?.matches), "listed values before"], [num(c.memory?.matches), "in the finished copy", c.memory?.matches === 0 ? "good" : "bad"], [num(c.memory?.pages_failed), "pages that could not be read"], [long((c.memory?.pages || 0) ? c.memory.seconds : 0), "to read it all"]]),
    !map && h("p", { class: "soft" }, "This job kept no list of pages, so the picture is the one in the signed file, in 512 parts."),
    Object.keys(sides).length ? inspector(sides, live) : empty("This job did not come as far as its memory."),
    who.length ? [h("h2", null, "Who held the values before cleaning"), h("p", { class: "soft" }, "A page that two programs share counts for both."), table([["Program", r => r.who], ["As its", r => r.kind], ["Pages", r => num(r.pages), "n"], ["Values", r => num(r.values), "n"]], who.slice(0, 30))] : null,
    c.memory && [h("h2", null, "The independent check of the finished copy"), scan(c.memory), h("h2", null, "Across page edges"), cross(c.memory)],
    c.memory_before && [h("h2", null, "The same check before cleaning"), scan(c.memory_before), cross(c.memory_before), c.memory_before.splits?.length ? h("details", null, h("summary", null, "Where the two parts of each may be"), table([["Value", s => mono(s.value)], ["Kind", s => s.kind], ["Form", s => s.form], ["Parts", s => s.parts.join(" and ") + " bytes"], ["Places", s => mono(s.places.map(p => "0x" + p.toString(16)).join(", "))]], c.memory_before.splits)) : null],
  ];
});
export const storage = about("storage", "Storage inspector", "Every block of every disk of the finished copy, files and unused space alike.", async j => {
  const e = await signed(j), c = e.checks, s = stageOf(await get(`/jobs/${j.job}`), "separate disks").disks || [];
  return [
    (c.disks || []).map((d, i) => { const a = e.artifact?.disks?.[i], w = s.find(x => x.disk === a?.name); return [h("h2", null, a ? `Disk ${a.name}` : `Disk ${i + 1}`), still(coarse(d), `Disk: ${num(d.matches)} listed values in ${num(d.pages_read)} pages`), key(), scan(d), facts([["Written anew", w && `${num(Math.round(w.bytes_written / 1048576))} MiB, and compared: ${w.compared}`], ["Size", a && `${num(Math.round(a.bytes / 1073741824))} GiB`], ["virtax’s name for it", a && mono(a.disk)]])]; }),
    h("h2", null, "Independence from production"), c.separation ? facts([["Layers that still belong to the source", h("span", { class: c.separation.source_layers ? "bad" : "good" }, num(c.separation.source_layers))], ["Layers of its own memory", num(c.separation.memory_layers)], ["Disks written anew", c.separation.disks_written_anew ? "yes" : "no"]]) : h("p", null, "This policy does not ask for it."),
    c.detection?.archives && [h("h2", null, "Compressed files"), h("pre", null, JSON.stringify(c.detection.archives, null, 2))],
  ];
});
export const database = about("database", "Database inspector", "Which columns held personal data, and whether the database is still whole.", async j => {
  const [e, full] = await Promise.all([signed(j), get(`/jobs/${j.job}`)]), c = e.checks, d = c.detection || {}, clean = stageOf(full, "clean"), fields = new Set(e.policy.fields), values = stageOf(full, "inventory").values || {};
  const rows = Object.entries(d.detected || {}).map(([k, n]) => { const [place, kind] = k.split(": "); return { place, kind, n, listed: fields.has(place) }; });
  return [
    sums([[num(c.app?.indexes_checked), "indexes the database checked itself"], [num(rows.length), "columns in which something looks personal"], [num(e.policy.fields.length), "fields that the policy lists"]]),
    h("h2", null, "Looks personal"), h("p", { class: "soft" }, "Found in the source by looking at values, whatever the policy says. A count, never a value."),
    table([["Column", r => mono(r.place)], ["Looks like", r => r.kind], ["Rows", r => num(r.n), "n"], ["", r => (r.listed ? state("Listed, replaced", "good") : state("Covered by another listed value, or allowed by the policy"))]], rows, "Nothing that looks personal was found."),
    h("h2", null, "Could not be looked into"), h("p", null, list(d.not_looked_into)),
    h("h2", null, "Values that were replaced"), table([["Where from", r => mono(r[0])], ["Different values", r => num(r[1]), "n"]], Object.entries(values)),
    clean.holds?.tables && [h("h2", null, "Rows after cleaning"), table([["Table", r => mono(r[0])], ["Rows", r => num(r[1]), "n"]], Object.entries(clean.holds.tables))],
    c.cache && [h("h2", null, "Cache"), h("pre", null, JSON.stringify(c.cache, null, 2))],
  ];
});

// Proof

export const verify = about("verify", "Verification centre", "What was checked, by whom, and what was not.", async j => {
  const said = await get(`/jobs/${j.job}/verify`), got = said.genuine ? await get(`/jobs/${j.job}/evidence`) : null, e = got?.evidence, c = e?.checks || {}, frame = h("div");
  const row = (what, good, how) => ({ what, good, how });
  const rows = e ? [
    row("Memory holds no listed value", c.memory?.matches === 0 && !c.memory.pages_failed && !c.memory.splits_unresolved, c.memory && `${num(c.memory.matches)} in ${num(c.memory.pages_read)} pages`),
    row("No disk does", c.disks?.length && c.disks.every(d => d.matches === 0 && !d.pages_failed), `${num((c.disks || []).reduce((n, d) => n + d.pages_read, 0))} pages of ${(c.disks || []).length} disks`),
    row("virtax’s record of the machine does not either", c.record?.values_found === 0, `${num(c.record?.values_found)} found`),
    row("The copy has no way out", c.network && c.network.reached === 0, c.network && `${num(c.network.tried)} ways tried, ${num(c.network.reached)} worked`),
    row("The app works", !!c.app?.health && c.app.health !== "failed", c.app?.health),
    row("The bug is still there", c.bug?.after === "present" || !c.bug, c.bug ? `before ${c.bug.before}, after ${c.bug.after}` : "the policy names no bug"),
    row("The source refuses the copy’s credentials", !c.credentials || c.credentials.accepted_by_source === undefined, c.credentials && `${num(c.credentials.refused_by_source)} refused`),
    row("The copy does not depend on production’s layers", c.separation ? c.separation.source_layers === 0 : null, c.separation ? `${num(c.separation.source_layers)} layers of the source` : "not asked for"),
    row("The source is as it was", c.source?.unchanged, c.source && `compared: ${list(c.source.compared)}`),
    ...ownChecks(c.own_checks).map(x => row(`Your own check: ${x.name}`, x.good, x.how)),
  ] : [];
  return [
    h("p", null, said.genuine ? state(said.release ? "Genuine, and it allows a release" : "Genuine, and it allows no release now", said.release ? "good" : "wait") : state("Not genuine", "bad")), said.why?.length ? h("div", { class: "error" }, h("p", null, said.why.join("; "))) : null,
    h("div", { class: "row" }, act("Save the signed file", () => save("GET", `/jobs/${j.job}/proof`, `${j.job}.proof`), { main: true }), act("Save a PDF", () => save("GET", `/jobs/${j.job}/pdf`, `${j.job}.pdf`)), act("Read the report here", async () => { frame.replaceChildren(h("iframe", { title: `Report of ${j.job}`, sandbox: "", src: URL.createObjectURL(await (await ask("GET", `/jobs/${j.job}/report`)).blob()) })); frame.scrollIntoView(); }), may("make") && act("Attack this signed file", async () => { await send("POST", "/challenges", { job: j.job }); location.hash = "#/adversarial"; })),
    e && [h("h2", null, "What was checked"), table([["", r => (r.good === null ? state("Not asked for") : r.good ? state("Yes", "good") : state("No", "bad"))], ["Claim", r => r.what], ["What was seen", r => r.how || ""]], rows),
      h("h2", null, "What was not checked"), h("ul", null, e.not_checked.map(x => h("li", null, x))),
      h("h2", null, "What exactly it is about"), facts([["Valid", `${when(e.made_at)} to ${when(e.expires_at)}`], ["Artifact", mono(e.artifact?.point)], ["Its configuration", mono(e.artifact?.config)], ["Its memory", mono(e.artifact?.memory?.digest)], ["Policy", mono(e.policy.digest)], ["Engine", mono(e.software.engine)], ["virtax", mono(e.software.virtax)], ["Kernel and processors", `${e.software.kernel}, ${e.software.processors}`]]),
      table([["Program", r => mono(r[0])], ["Digest", r => mono(r[1])]], Object.entries(e.software.programs)),
      h("p", { class: "soft" }, "Anyone can verify the file without this service: ", h("code", null, `nobody-proof verify ${j.job}.proof --trust proof.key.pub`))],
    frame,
  ];
});
const HOW = { lost: ["Lost", "bad"], gained: ["New", "wait"], changed: ["Changed", "wait"], worse: ["Worse", "bad"], look: ["Look at it", "wait"], told: ["Different", "soft"] };
export const states = about("state", "State comparison", "What is different in the copy, apart from the values that were replaced.", async j => {
  const full = await get(`/jobs/${j.job}`), clean = stageOf(full, "clean"), others = (await made()).filter(o => o.proof && o.job !== j.job && o.source === j.source), out = h("div");
  const text = x => (x === null || x === undefined ? "" : typeof x === "object" ? mono(JSON.stringify(x)) : String(x));
  return [
    clean.changes ? [h("h2", null, "The copy against its source"), h("p", { class: "soft" }, "Tables and rows, files, programs and open ports."), table([["", c => state(...(HOW[c.how] || [c.how, "soft"]))], ["What", c => c.what], ["Source", c => text(c.before)], ["Copy", c => text(c.after)]], clean.changes, "Nothing else is different."), clean.state?.fingerprint && facts([["Fingerprint of its state", mono(clean.state.fingerprint)]])] : empty("This job was made before the engine compared states. Newer ones show tables, files, programs and ports here."),
    h("h2", null, "Against another job of the same machine"),
    others.length ? [form([{ name: "old", label: "The earlier one", kind: "pick", need: true, options: others.map(o => [o.job, `${when(o.began)}, ${o.job}`]) }], "Compare", async t => { const r = await get(`/jobs/${t.old}/compare/${j.job}`); out.replaceChildren(h("h3", null, r.worse ? state("Checked less well than that one", "bad") : state("Not worse", "good")), table([["", f => state(...HOW[f.how])], ["What", f => f.text]], r.found, "Nothing is worse or new.")); }), out] : h("p", null, "There is no other job of this machine."),
  ];
});
export const bug = about("bug", "Bug preservation", "A copy without the bug is of no use, so it is refused.", async j => {
  const e = await signed(j), b = e.checks.bug, past = ((await maybe("/history"))?.history || []).filter(r => r.source === j.source).reverse();
  return [
    b ? sums([[b.before, "in the source", b.before === "present" ? "good" : "bad"], [b.after, "in the finished copy", b.after === "present" ? "good" : "bad"], [num(e.checks.app?.same_processes), "processes and open transactions are still the same ones"]]) : empty("This policy names no bug to keep."),
    facts([["The check that was run", mono(e.policy.bug_check)], ["The app’s own check", mono(e.policy.health_check)], ["The app said", e.checks.app?.health]]), h("p", { class: "soft" }, "The same script was run in a fork of the source and in the finished copy. Its digest is in the signed file."),
    h("h2", null, "In every job of this machine"), table([["Job", r => job(r.job)], ["Result", r => r.result], ["Found before", r => num(r.before), "n"], ["After", r => num(r.after), "n"], ["Time", r => long(r.seconds), "n"]], past),
  ];
});
export async function adversarial(_, live) {
  const [{ challenges }, jobs] = await Promise.all([get("/challenges"), made()]);
  return [
    top("Adversarial testing", "Nobody’s own defences, attacked. Invented values are hidden in noise from the checker, and a signed file is changed in every way that somebody might."),
    may("make") && form([{ name: "job", label: "Signed file to attack as well", kind: "pick", none: "only the checker", options: jobs.filter(j => j.proof).map(j => [j.job, `${j.source}, ${when(j.began)}`]) }], "Attack", async t => { await send("POST", "/challenges", t); live.again(); }),
    challenges.length ? challenges.map((r, i) => h("details", { open: i === 0 }, h("summary", null, h("strong", null, when(r.at)), " ", r.stood ? state("Stood", "good") : state("Fell", "bad"), ` ${r.job || "the checker alone"}, ${long(r.seconds)}`), table([["", x => (x.stood === null ? state("Not claimed") : x.stood ? state("Stood", "good") : state("Fell", "bad"))], ["Attack", x => x.what], ["Caught", x => `${num(x.caught)} of ${num(x.tried)}`, "n"], ["False alarms", x => num(x.false_alarms), "n"]], r.rows))) : empty("No attack was tried here yet."),
    h("p", { class: "soft" }, "Not claimed: a form in which the checker does not say that it finds a value. It is measured so that nobody takes it for covered."),
  ];
}
export async function evidence() {
  const [every, worse] = await Promise.all([made(), maybe("/regressions")]), box = h("div");
  const show = q => box.replaceChildren(table([["Job", j => job(j.job)], ["Machine", j => j.source], ["State", j => stateOf(j)], ["Began", j => ago(j.began)], ["Approved by", j => list(j.approved_by || [])], ["", j => j.proof && h("div", { class: "row" }, go(at("verify", j.job), "Verify", "button"), act("Save", () => save("GET", `/jobs/${j.job}/proof`, `${j.job}.proof`)))]], every.filter(j => JSON.stringify(j).toLowerCase().includes(q.toLowerCase())), "No job matches."));
  show("");
  return [
    top("Evidence", "Every job has a journal, and every verified one a signed file. They stay when the copy is removed.", may("audit") && act("Save a report of 30 days", () => save("GET", "/records", "nobody-records.html"), { main: true })),
    worse?.compared?.length ? [h("h2", null, "The newest job of each machine against the one before"), table([["Machine", c => c.source], ["", c => (c.worse ? state("Worse", "bad") : state("Not worse", "good"))], ["Newest", c => job(c.new)], ["Before", c => job(c.old)], ["What is different", c => c.found.map(f => h("div", null, f.text))]], worse.compared)] : null,
    h("h2", null, "All jobs"), h("p", null, h("label", null, "Find", h("input", { type: "search", oninput: e => show(e.target.value), style: { "max-width": "340px" } }))), box,
  ];
}

// Use

export async function library(_, live) {
  const { copies } = await get("/copies"), box = h("div");
  const show = q => box.replaceChildren(table([["Copy", c => h("div", null, go(at("library", c.job), c.name || c.source), h("br"), mono(c.job))], ["Of", c => c.source], ["Made", c => when(c.made_at)], ["Time", c => (c.revoked ? state("Revoked", "bad") : left(c.expires_at))], ["Tags", c => list(c.tags || [])], ["", c => usable(c) && may("work") && go(at("workspaces", "new", c.job), "Work in it", "button")]], copies.filter(c => JSON.stringify(c).toLowerCase().includes(q.toLowerCase())), copies.length ? "No copy matches." : "There is no copy that can be used now."));
  show("");
  return [top("Environment library", "Every verified copy that is still there. One that is over or revoked cannot be opened.", may("make") && go("create", "Make a copy", "button main")), h("p", null, h("label", null, "Find", h("input", { type: "search", oninput: e => show(e.target.value), style: { "max-width": "340px" } }))), box];
}
export async function copy([name], live) {
  const c = await get(`/copies/${at(name)}`);
  return [
    top(c.name || c.source, mono(c.job), usable(c) && may("work") && go(at("workspaces", "new", c.job), "Work in it", "button main"), go(at("verify", c.job), "Evidence", "button"), may("make") && act("Archive", async () => { await send("DELETE", `/copies/${at(c.job)}`); location.hash = "#/library"; }, { risk: true, sure: "Remove this copy? Its signed file stays." })),
    facts([["Made from", c.source], ["Kept moment it was made from", c.capture], ["Made", when(c.made_at)], ["Time", c.revoked ? state("Revoked", "bad") : left(c.expires_at)], ["Tags", list(c.tags || [])], ["Workspaces from it", c.workspaces?.length ? c.workspaces.map(w => [go(at("workspaces", w), w), " "]) : "none"], ["Fixes tried against it", list(c.fixes)]]),
    may("make") && [h("h2", null, "Name and tags"), form([{ name: "called", label: "Name", kind: "name", value: c.name }, { name: "tags", label: "Tags", kind: "names", value: (c.tags || []).join(" "), help: "With spaces between" }], "Save", async t => { await send("PUT", `/copies/${at(c.job)}`, t); say("Saved."); live.again(); })],
  ];
}
export async function workspaces(args, live) {
  if (args[0] && args[0] !== "new") return workspace(args, live);
  const [{ workspaces: every }, lib] = await Promise.all([get("/workspaces"), maybe("/copies")]), copies = (lib?.copies || []).filter(usable);
  return [
    top("Developer workspaces", "A sealed machine of your own from a verified copy, which is read again first. It has the bug, and no way out."),
    table([["Name", w => go(at("workspaces", w.name), w.name)], ["Copy", w => mono(w.copy)], ["Whose", w => w.owner], ["State", w => (w.over ? state("Over", "bad") : w.asleep ? state("Asleep") : state("Awake", "good"))], ["Memory", w => `${num(w.memory)} MiB`, "n"], ["Time", w => left(w.until)]], every, "You have no workspace."),
    h("h2", null, "A new one"), form([{ name: "name", label: "Name", kind: "name", need: true }, lib ? { name: "copy", label: "From the copy", kind: "pick", need: true, value: args[1], options: copies.map(c => [c.job, `${c.name || c.source}, ${when(c.made_at)}`]) } : { name: "copy", label: "From the copy", kind: "name", need: true, help: "Its job, name or machine" }, { name: "hours", label: "Hours", kind: "number", value: 8, min: 1 }, { name: "cpus", label: "Processors", kind: "number", min: 1, help: "As many as its source had unless given" }, { name: "memory", label: "Memory in MiB", kind: "number", min: 256 }, { name: "agent", label: "For a program that writes code", kind: "tick", help: "It can then never be let online" }], "Make it", async t => { say("Reading the whole copy again first. This takes about half a minute."); await send("POST", "/workspaces", t); location.hash = `#/workspaces/${t.name}`; }),
    may("work") && [h("h2", null, "Fixes"), ...(await fixList(live))],
  ];
}
async function workspace([name], live) {
  const w = await get(`/workspaces/${at(name)}`), p = `/workspaces/${at(name)}`, out = h("div", { class: "chat" }), net = h("div");
  const did = (line, r) => { out.append(h("pre", null, `$ ${line}\n${r.out ?? r.output ?? ""}${r.errors || r.err || ""}${r.code ? `\n(ended with ${r.code})` : ""}`)); out.scrollTop = out.scrollHeight; };
  const simple = (what, path, body, more) => act(what, async () => { const r = await send("POST", p + path, body); if (path === "/check") say(`The app: ${r.health}. The bug: ${r.bug}.`, r.health === "failed"); else live.again(); }, more);
  const past = [], line = h("input", { name: "line", "aria-label": "A line for its shell", autocomplete: "off", spellcheck: "false", class: "mono", placeholder: "ps aux" });
  let back = 0;
  line.onkeydown = e => { if (e.key === "ArrowUp" && past.length) { back = Math.min(past.length, back + 1); line.value = past.at(-back); e.preventDefault(); } if (e.key === "ArrowDown") { back = Math.max(0, back - 1); line.value = back ? past.at(-back) : ""; } };
  const shell = h("form", { class: "row", onsubmit: async e => { e.preventDefault(); const text = line.value; if (!text.trim() || line.disabled) return; past.push(text); back = 0; line.value = ""; line.disabled = true; try { did(text, await send("POST", p + "/run", { script: text })); } catch (x) { say(x.message, true); } line.disabled = false; line.focus(); } }, h("div", { style: { flex: "1" } }, line), h("button", { class: "main" }, "Run"));
  return [
    top(w.name, h("span", null, "From ", mono(w.copy), `, ${w.owner}’s, ${left(w.until)}${w.online ? ", CAN REACH THE OUTSIDE" : ", no way out"}`), simple("Is the bug there?", "/check", null, { main: true }), w.asleep ? simple("Wake it", "/wake") : simple("Put to sleep", "/sleep"), may("open") && !w.agent && simple(w.online ? "Seal it again" : "Let it online", "/online", { on: !w.online }, w.online ? {} : { sure: "This machine can then reach the outside. Mail that the app has waiting could go out. Go on?" }), act("Remove", async () => { await send("DELETE", p); location.hash = "#/workspaces"; }, { risk: true, sure: "Remove this workspace with all it saved?" })),
    h("h2", null, "Shell"), out, shell, h("p", { class: "soft" }, "Each line begins in the folder where the last one ended. For a full terminal: ", h("code", null, `nobody workspace shell ${w.name}`), ". To use the app in your browser: ", h("code", null, `nobody workspace forward ${w.name} 9000`)),
    h("h2", null, "Saved moments"), h("p", { class: "row" }, (w.saved || []).length ? w.saved.map(s => { const label = s.label || s; return act(`Back to ${label}`, async () => { await send("POST", p + "/back", { label }); live.again(); }, { sure: `As it was at ${label}? What happened since is lost.` }); }) : "Nothing is saved yet."),
    form([{ name: "label", label: "Save it as it is now, called", kind: "name", need: true }], "Save", async t => { await send("POST", p + "/save", t); live.again(); }),
    h("h2", null, "Files"), h("div", { class: "two" },
      form([{ name: "path", label: "Bring out a file", hint: "/app/main.py", need: true }], "Save it here", async t => { const r = await send("POST", p + "/read", t); const raw = Uint8Array.from(atob(r.base64), c => c.charCodeAt(0)); h("a", { href: URL.createObjectURL(new Blob([raw])), download: t.path.split("/").pop() }).click(); }),
      form([{ name: "file", label: "Put in a file", kind: "file", need: true }, { name: "path", label: "As", hint: "/app/main.py", need: true }], "Put it in", async t => { await send("POST", p + "/write", { path: t.path, base64: await base64(t.file) }); say(`Wrote ${t.path}.`); })),
    h("h2", null, "What the app tries to send"), h("p", { class: "soft" }, "Programs of Nobody’s can stand in for outside services. They take every mail and request, answer that all is well, and send nothing on."),
    w.stand_ins?.length ? h("p", null, `In place of ${list(w.stand_ins)}`) : form([{ name: "services", label: "Services", need: true, wide: true, hint: "smtp.example.com:25=mail api.pay.example:80=web" }], "Stand in for them", async t => { await send("POST", p + "/standin", t); live.again(); }),
    act("Look now", async () => { const t = await get(p + "/traffic"); net.replaceChildren(table([["When", s => when(s.at)], ["To", s => s.to], ["What", s => (s.broke_off ? "broke off" : s.kind === "mail" ? `a mail to ${num(s.recipients)}` : `${s.method} ${s.path}`)], ["Bytes", s => num(s.bytes), "n"]], [...t.sent].reverse(), "Nothing was sent to a stand-in."), t.trying.length ? h("p", null, `Trying in vain: ${list(t.trying)}`) : ""); }), net,
    h("h2", null, "Who may use it, and its size"), h("p", null, `Shared with ${list(w.shared)}. `, (w.shared || []).map(s => act(`Not with ${s}`, async () => { await send("POST", p + "/unshare", { person: s }); live.again(); }, { plain: true }))),
    h("div", { class: "two" }, form([{ name: "person", label: "Share with", kind: "name", need: true }], "Share", async t => { await send("POST", p + "/share", t); live.again(); }), form([{ name: "to", label: "A second one as this is now, called", kind: "name", need: true }], "Copy it", async t => { await send("POST", p + "/clone", t); location.hash = `#/workspaces/${t.to}`; })),
    form([{ name: "cpus", label: "Processors", kind: "number", min: 1, value: w.cpus }, { name: "memory", label: "Memory in MiB", kind: "number", min: 256, value: w.memory }], "Change its size", async t => { await send("POST", p + "/size", t); live.again(); }),
    h("h2", null, "Propose a fix from here"), fixForm(live, { copy: w.copy, workspace: w.name }),
    h("h2", null, "What was done in it"), table([["When", l => when(l.at)], ["By", l => l.person], ["What", l => l.did], ["", l => mono(Object.entries(l).filter(([k]) => !["at", "person", "did"].includes(k)).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", "))]], [...w.log].reverse().slice(0, 60)),
  ];
}
const base64 = file => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(",")[1] || ""); r.onerror = () => no(new Error("The file could not be read")); r.readAsDataURL(file); });
const fixForm = (live, more) => form([{ name: "name", label: "Name", kind: "name", need: true }, !more.copy && { name: "copy", label: "Against the copy", kind: "name", need: true, help: "A job, a name or a machine" }, { name: "script", label: "The fix, as a script that runs in the machine", kind: "text", need: true }], "Propose it", async t => { await send("POST", "/fixes", { ...t, ...more }); say(`Proposed ${t.name}. Now try it.`); live.again(); });
const FIX = { works: "good", accepted: "good", fails: "bad", rejected: "bad" };
async function fixList(live, names) {
  const fixes = (await get("/fixes")).fixes.filter(f => !names || names.includes(f.name)), box = h("div");
  return [table([["Fix", f => act(f.name, async () => { const one = await get(`/fixes/${at(f.name)}`); box.replaceChildren(h("h3", null, f.name), h("pre", null, one.script)); }, { plain: true })], ["By", f => f.by], ["State", f => state(f.state, FIX[f.state])], ["Last try", f => (f.tries.length ? `${f.tries.at(-1).result}, ${when(f.tries.at(-1).at)}` : "not tried")], ["Changed", f => (f.tries.length ? f.tries.at(-1).changes.map(c => h("div", null, `${c.how} ${c.what}`)) : "")],
    ["", f => h("div", { class: "row" }, act("Try it", async () => { say("Starting a fresh machine that has the bug."); const r = await send("POST", `/fixes/${at(f.name)}/try`); say(r.fixes.map(x => `${x.name}: ${x.result}`).join(". ")); live.again(); }), may("approve") && f.state === "works" && act("Accept", async () => { await send("POST", `/fixes/${at(f.name)}/accept`); live.again(); }, { main: true }), may("approve") && !["rejected", "accepted"].includes(f.state) && act("Reject", async () => { await send("POST", `/fixes/${at(f.name)}/reject`); live.again(); }), act("Remove", async () => { await send("DELETE", `/fixes/${at(f.name)}`); live.again(); }, { risk: true, sure: `Remove the fix ${f.name}?` }))]], fixes, "No fix was proposed yet."), box];
}
const INCIDENT = { open: "wait", fixed: "good", archived: "soft" };
export async function incidents(args, live) {
  if (args[0]) return incident(args, live);
  const [{ incidents: every }, pol] = await Promise.all([get("/incidents"), maybe("/policies")]);
  return [
    top("Incidents", "What went wrong, the clean copies that show it, and the fixes that were tried."),
    table([["Name", i => go(at("incidents", i.name), i.name)], ["What", i => i.title], ["State", i => state(i.state, INCIDENT[i.state])], ["Looks into it", i => i.assigned || "nobody"], ["Machine", i => i.source || ""], ["Copies", i => num(i.copies.length), "n"], ["Fixes", i => num(i.fixes.length), "n"]], [...every].reverse(), "No incidents."),
    h("h2", null, "Open one"), form([{ name: "name", label: "Name", kind: "name", need: true }, { name: "title", label: "What goes wrong", need: true }, { name: "source", label: "Machine", kind: "name" }, { name: "policy", label: "Policy for its copies", kind: "pick", options: (pol?.policies || []).filter(p => !p.wrong).map(p => p.name) }, { name: "issue", label: "Its address in your issue tracker", hint: "https://" }], "Open it", async t => { await send("POST", "/incidents", t); location.hash = `#/incidents/${t.name}`; }),
  ];
}
async function incident([name], live) {
  const i = await get(`/incidents/${at(name)}`), p = `/incidents/${at(name)}`, out = h("div"), copies = (await maybe("/copies"))?.copies || [];
  return [
    top(i.title, h("span", null, i.name, ", ", state(i.state, INCIDENT[i.state])), ["open", "fixed", "archived"].filter(s => s !== i.state).map(s => act({ open: "Open it again", fixed: "It is fixed", archived: "Archive" }[s], async () => { await send("POST", p + "/state", { state: s }); live.again(); }, { main: s === "fixed" })), act("Export", () => save("POST", p + "/export", `${i.name}.zip`, {}))),
    facts([["Looks into it", i.assigned || "nobody"], ["Machine", i.source], ["Kept moment", i.capture], ["Elsewhere", /^https?:\/\//.test(i.issue || "") ? h("a", { href: i.issue, rel: "noreferrer noopener", target: "_blank" }, i.issue) : i.issue], ["Workspaces", i.workspaces.length ? i.workspaces.map(w => [go(at("workspaces", w), w), " "]) : "none"]]),
    h("h2", null, "Clean copies that show it"), i.copies.length ? h("p", { class: "row" }, i.copies.map(c => job(c))) : h("p", null, "None yet."),
    copies.length ? form([{ name: "job", label: "Add a copy", kind: "pick", need: true, options: copies.map(c => [c.job, `${c.name || c.source}, ${when(c.made_at)}`]) }], "Add", async t => { await send("POST", p + "/copy", t); live.again(); }) : null,
    h("h2", null, "Fixes"), ...(may("work") ? await fixList(live, i.fixes.map(f => f.name)) : [table([["Fix", f => f.name], ["By", f => f.by], ["State", f => state(f.state, FIX[f.state])]], i.fixes)]),
    i.fixes.length > 1 && act("Try them all side by side", async () => { const r = await send("POST", p + "/compare"); out.replaceChildren(table([["Fix", f => f.name], ["Result", f => state(f.result, f.result === "works" ? "good" : "bad")], ["Time", f => long(f.seconds), "n"], ["Changes", f => num(f.changes.length), "n"]], r.fixes)); }), out,
    may("work") && i.copies.length ? [h("h3", null, "Propose one"), fixForm(live, { copy: i.copies.at(-1), incident: i.name })] : null,
    h("h2", null, "Logs and traces"), h("p", { class: "soft" }, "What looks personal in a file is counted. Then only an operator or a security administrator can read it, and it is left out of an export."),
    table([["File", f => f.file], ["Bytes", f => num(f.bytes), "n"], ["Looks personal", f => (Object.keys(f.looks_personal).length ? state(Object.entries(f.looks_personal).map(([k, n]) => `${n} ${k}`).join(", "), "bad") : state("Nothing", "good"))], ["By", f => f.by], ["", f => act("Read", async () => { const r = await send("POST", p + "/read", { file: f.file }); out.replaceChildren(h("h3", null, f.file), h("pre", null, new TextDecoder().decode(Uint8Array.from(atob(r.base64), c => c.charCodeAt(0))))); })]], i.files, "No files."),
    form([{ name: "file", label: "Add a file", kind: "file", need: true }], "Add", async t => { await send("POST", p + "/attach", { file: t.file.name.replace(/[^A-Za-z0-9._-]/g, "-").slice(0, 40), base64: await base64(t.file) }); live.again(); }),
    h("h2", null, "Its story"), table([["When", n => when(n.at)], ["By", n => n.by || n.person], ["", n => n.text || n.did]], [...(i.notes || [])].reverse(), "Nobody has written anything."),
    form([{ name: "text", label: "Add to it", kind: "text", need: true }], "Add", async t => { await send("POST", p + "/note", t); live.again(); }), form([{ name: "person", label: "Who looks into it", kind: "name", need: true }], "Assign", async t => { await send("POST", p + "/assign", t); live.again(); }),
  ];
}

// Control

const START = `# Which machine, and which values must not be in the copy.
version: 1
source: my-machine
database: {kind: postgres, name: app, user: app}
fields: [customers.email, customers.name, customers.phone]
detect: [email, phone, card, name, iban, ssn, address, birth]   # one that is found and not listed stops the job
checks:
  health: checks/health.sh           # exits 0 when the app works
  bug: checks/bug.sh                 # prints present or absent
keep: [/usr/local/bin/postgres]      # must still be the same processes
require: {separate_from_source: true}
expires_after: 24h
`;
export async function policies(args, live) {
  if (args[0]) return policy(args, live);
  const { policies: every } = await get("/policies");
  return [
    top("Privacy policies", "Each names a machine, the customer fields that are replaced, and the checks that a copy must pass.", may("admin") && go("policies/new", "Write one", "button main")),
    table([["Policy", p => go(at("policies", p.name), p.name)], ["Machine", p => p.source || ""], ["Fields", p => (p.fields ? num(p.fields.length) : ""), "n"], ["Credentials", p => num(p.credentials ?? 0), "n"], ["", p => (p.wrong ? state(p.wrong, "bad") : p.breaks.length ? state(`Breaks a rule: ${list(p.breaks)}`, "bad") : state("Right", "good"))], ["Digest", p => mono((p.digest || "").slice(0, 16))]], every, "No policy yet."),
  ];
}
async function policy([name], live) {
  const fresh = name === "new", p = fresh ? { text: START, wrong: [], scripts: [] } : await get(`/policies/${at(name)}`), { policies: every } = await get("/policies"), out = h("div");
  return [
    top(fresh ? "A new policy" : name, fresh ? "List what may not be in a copy. Scripts must be on the server already." : `For the machine ${p.source || "?"}`, !fresh && may("make") && !p.wrong.length && go(at("create", name), "Make a copy by it", "button main")),
    !fresh && h("p", null, p.wrong.length ? state(p.wrong.join("; "), "bad") : state("It can be used", "good")),
    p.policy && [h("h2", null, "What it asks for"), facts([["Fields that are replaced", mono(list(p.policy.fields))], ["Credentials that get new ones", list(p.policy.credentials)], ["Looks for personal data of the kinds", list(p.policy.detect)], ["A copy lives", p.policy.expires_after], ["Another person approves", p.policy.approval ? "yes" : "no"], ["Stands apart from the source’s storage", p.policy.separate ? "yes" : "no"], ["Takes over from", list(p.from)], ["Digest", mono(p.digest)]])],
    h("h2", null, "Text"),
    may("admin") ? form([fresh && { name: "name", label: "Name", kind: "name", need: true }, { name: "text", label: "YAML", kind: "text", long: true, need: true, value: p.text, help: p.scripts?.length ? `Scripts on the server: ${list(p.scripts)}` : "It is only taken when it is right" }], "Save", async t => { const to = t.name || name; await send("PUT", `/policies/${at(to)}`, { text: t.text }); say("Saved. New jobs use it."); if (fresh) location.hash = `#/policies/${to}`; else live.again(); }) : h("pre", null, p.text),
    !fresh && every.length > 1 && [h("h2", null, "Against another"), form([{ name: "old", label: "Compare with", kind: "pick", need: true, options: every.filter(o => o.name !== name).map(o => o.name) }], "Compare", async t => { const r = await get(`/policies/${at(t.old)}/compare/${at(name)}`); out.replaceChildren(table([["What", d => d.what], ["There", d => mono(list(d.gone) === "none" ? String(d.was ?? "") : list(d.gone))], ["Here", d => mono(d.new ? list(d.new) : String(d.is ?? ""))]], r.differences, "They are the same rules.")); }), out],
  ];
}
const DO = { make: "Make a copy", capture: "Keep a machine as it is", regress: "Compare each machine’s last job with the one before", fixes: "Try every accepted fix in the newest copy", expire: "Remove what is over", recover: "Clear up after what was interrupted", look: "Ask every environment how it is", renew: "Renew copies whose time ends within a day", comply: "Check the policies against the rules" };
export async function automation(_, live) {
  const [{ schedules, waiting, running }, { policies: pol }] = await Promise.all([get("/schedules"), get("/policies")]), one = (s, what) => act({ pause: "Pause", resume: "Go on", now: "Now" }[what], async () => { await send("POST", `/schedules/${at(s.name)}/${what}`); live.again(); });
  return [
    top("Automation", "What is done by itself while this service runs. What was missed while it was off is done once."),
    table([["Name", s => s.name], ["What", s => DO[s.what] || s.what], ["With", s => (s.policy ? s.policy.split("/").pop() : s.source || "")], ["When", s => s.when], ["Next", s => (s.paused ? state("Paused") : s.next > 1e12 ? "when that one has ended well" : when(s.next))], ["Last", s => (s.runs.length ? h("span", null, state(s.runs.at(-1).code ? "Failed" : "Well", s.runs.at(-1).code ? "bad" : "good"), ` ${when(s.runs.at(-1).at)}`) : "never")], ["", s => may("make") && h("div", { class: "row" }, one(s, s.paused ? "resume" : "pause"), one(s, "now"), act("Remove", async () => { await send("DELETE", `/schedules/${at(s.name)}`); live.again(); }, { risk: true, sure: `Remove the schedule ${s.name}?` }))]], schedules, "Nothing is done by itself yet."),
    h("h2", null, "The queue"), h("p", null, running ? h("span", null, "Running: ", running.startsWith("job-") ? job(running) : running) : "Nothing from the queue is running."), table([["Name", w => w.name], ["For", w => w.person], ["Priority", w => num(w.priority), "n"], ["Since", w => when(w.at)]], waiting, "Nothing waits."),
    may("make") && [h("h2", null, "Add one"), form([{ name: "name", label: "Name", kind: "name", need: true }, { name: "what", label: "What", kind: "pick", need: true, options: Object.entries(DO) }, { name: "when", label: "When", need: true, hint: "03:30", help: "6h, 1d, a time of the day, or after:NAME of another schedule" }, { name: "policy", label: "Policy, for a copy", kind: "pick", options: pol.filter(p => !p.wrong).map(p => p.name) }, { name: "source", label: "Machine, to keep one as it is", kind: "name" }, { name: "retries", label: "Try again when it fails", kind: "number", value: 0, help: "0 to 3 times" }, { name: "priority", label: "Priority", kind: "number", value: 5, min: 1, help: "1 is the first, 9 the last" }], "Add", async t => { await send("POST", "/schedules", t); live.again(); })],
    h("h2", null, "How they went"), table([["When", r => when(r.at)], ["Which", r => r.name], ["", r => state(r.code ? "Failed" : "Well", r.code ? "bad" : "good")], ["Time", r => long(r.seconds), "n"], ["It said", r => r.said]], schedules.flatMap(s => s.runs.map(r => ({ ...r, name: s.name }))).sort((a, b) => b.at - a.at).slice(0, 40)),
  ];
}
export async function integrations() {
  const [told, people] = await Promise.all([maybe("/hooks"), maybe("/people")]), services = (people?.people || []).filter(p => p.kind === "service");
  return [
    top("Integrations", "Every button here is a request to the same API that your own programs can use."),
    h("h2", null, "Who is told what happens"), h("p", { class: "soft" }, "Signed messages to your own address, such as a chat or a ticket system. They hold no customer value. Only the command line can add one, as it is where data leaves."),
    told ? [table([["Name", x => x.name], ["To", x => mono(x.host)], ["Of", x => list(x.events)], ["Last", x => (x.sent?.length ? mono(JSON.stringify(x.sent.at(-1)).slice(0, 140)) : "nothing was sent")]], told.hooks, "Nobody is told yet."), h("pre", null, "nobody hook add team https://chat.example.com/hook --event job.refused --event copy.revoked")] : h("p", null, "Your role cannot see these."),
    h("h2", null, "Programs with access"), people ? table([["Name", p => p.name], ["As", p => p.role], ["Until", p => (p.until ? when(p.until) : "no end")]], services, "No program has a token. Add one under Team.") : h("p", null, "Your role cannot see these."),
    h("h2", null, "Continuous integration"), h("p", null, "Tries a pull request in a sealed copy of production, on a runner of your own."),
    h("pre", null, "on: pull_request\njobs:\n  against-production:\n    if: github.event.pull_request.head.repo.full_name == github.repository\n    runs-on: [self-hosted, nobody]\n    steps:\n      - uses: actions/checkout@v4\n      - uses: 0xaje/Nobody@main\n        with: {policy: privacy.yaml, test: ./try-the-fix.sh}"),
    h("h2", null, "From a program"), h("p", null, "Python, TypeScript and the API description are in the repository’s ", h("code", null, "sdk"), " folder. ", h("a", { href: "#/docs/api" }, "Every request"), " is described here too."),
    h("pre", null, `curl -H "Authorization: Bearer $NOBODY_TOKEN" ${location.origin}/v1/copies`),
  ];
}
const LIMIT = { workspaces: "Workspaces at the same time", workspaces_each: "Workspaces of one person", workspace_memory: "MiB of memory of all workspaces together", waiting: "Jobs that wait their turn", free_disk: "GiB that must be free before anything is made", free_storage: "GiB of virtax's storage that must be free for each copy of a job", free_memory: "MiB that must be free before a workspace is made" };
export async function resources(_, live) {
  const r = await get("/resources");
  return [
    top("Resources", "What virtax uses on this host, and what Nobody may use of it."),
    sums([[num(r.machines), "machines"], [num(r.points), "kept points"], [num(r.disks), "disks"], [num(r.processors), "processors"]]),
    facts([["Memory", h("div", null, `${num(r.memory_used)} of ${num(r.memory)} MiB`, bar(r.memory_used, r.memory))], ["Storage", h("div", null, `${num(r.storage_used)} of ${num(r.storage)} GiB`, bar(r.storage_used, r.storage))], ["As the machines see their disks", `${num(r.disks_say)} GiB: what they share is stored once`], ["Workspaces", `${num(r.workspaces)}, with ${num(r.workspace_memory)} MiB awake`]]),
    h("h2", null, "Work in the last 30 days"), table([["Machine", s => s[0]], ["Jobs", s => num(s[1].jobs), "n"], ["Time", s => long(s[1].seconds), "n"]], Object.entries(r.spent)),
    h("h2", null, "Limits"), may("admin") ? form(Object.entries(r.limits).map(([k, v]) => ({ name: k, label: LIMIT[k] || k, kind: "number", value: v, need: true })), "Save", async t => { for (const [k, v] of Object.entries(t)) if (v !== r.limits[k]) await send("PUT", `/limits/${at(k)}`, { most: v }); say("Saved."); live.again(); }) : facts(Object.entries(r.limits).map(([k, v]) => [LIMIT[k] || k, num(v)])),
  ];
}

// Organisation

const ROLES = { auditor: "reads everything, changes nothing", developer: "works in copies", operator: "makes copies, opens them, runs schedules", reviewer: "approves copies and fixes", security: "reads the log, and can revoke a copy", agent: "a program that writes code: its own workspaces and nothing else", admin: "everything, and who may do what" };
const shownOnce = (code, kind) => h("div", { class: "error", style: { "border-color": "var(--good)" } }, h("p", null, kind === "service" ? "Its token, shown this once:" : "The code for them, shown this once. They enter it on the sign-in page within its time:"), h("pre", null, code), act("Copy it", async () => { await navigator.clipboard.writeText(code); say("Copied."); }));
export async function team(_, live) {
  const { people } = await get("/people"), out = h("div");
  return [
    top("Team", "Who may use this, as what, and for which projects."), out,
    table([["Name", p => h("div", null, p.name, p.email && h("div", { class: "soft" }, p.email))], ["As", p => h("span", { title: ROLES[p.role] }, p.role)], ["Projects", p => (p.projects ? list(p.projects) : "all")], ["", p => (p.invited ? state("Invited", "wait") : p.kind === "service" ? "a program" : "")], ["Until", p => (p.until ? `${when(p.until)} (${left(p.until)})` : "no end")], ["", p => may("admin") && act("Take access away", async () => { await send("DELETE", `/people/${at(p.name)}`); live.again(); }, { risk: true, sure: `${p.name} can then do nothing here, at once. Go on?` })]], people),
    may("admin") && [h("h2", null, "Invite somebody"), form([{ name: "name", label: "Name", kind: "name", need: true }, { name: "role", label: "As", kind: "pick", need: true, value: "developer", options: Object.entries(ROLES).map(([k, v]) => [k, `${k}: ${v}`]) }, { name: "email", label: "Email, for single sign-on", kind: "email" }, { name: "projects", label: "Only these projects", kind: "names", help: "With spaces between. All of them unless given" }, { name: "days", label: "For so many days", kind: "number", min: 1 }, { name: "service", label: "It is a program, not a person", kind: "tick" }], "Invite", async (t, f) => { const r = await send("POST", "/people", t); out.replaceChildren(shownOnce(r.token || r.code || r.invitation, t.service && "service")); f.reset(); out.scrollIntoView(); }),
      h("h2", null, "Change somebody’s access"), form([{ name: "name", label: "Who", kind: "pick", need: true, options: people.map(p => p.name) }, { name: "role", label: "As", kind: "pick", none: "as before", options: Object.keys(ROLES) }, { name: "projects", label: "Only these projects", kind: "names" }, { name: "days", label: "For so many days from now", kind: "number", min: 1 }, { name: "all_projects", label: "All projects", kind: "tick" }], "Change", async ({ name, ...t }) => { await send("PUT", `/people/${at(name)}`, t); say("Changed."); live.again(); })],
  ];
}
export async function audit() {
  const a = await get("/audit"), box = h("div"), rows = [...a.entries].reverse();
  const show = q => box.replaceChildren(table([["When", e => when(e.at || e.time)], ["Who", e => e.person || e.who], ["Did", e => e.did || e.what], ["To", e => (/^job-/.test(e.to || "") ? job(e.to) : e.to || "")], ["", e => (String(e.came).startsWith("refused") ? h("span", { class: "bad" }, e.came) : e.came)]], rows.filter(e => JSON.stringify(e).toLowerCase().includes(q.toLowerCase())).slice(0, 300), "Nothing matches."));
  show("");
  return [
    top("Audit log", "Every line holds the digest of the one before, so that a changed or missing line shows.", act("Save a report of 30 days", () => save("GET", "/records", "nobody-records.html"), { main: true }), act("Save the log", async () => { h("a", { href: URL.createObjectURL(new Blob([JSON.stringify(a, null, 2)])), download: "nobody-audit.json" }).click(); })),
    h("p", null, a.whole ? state(`Whole, ${num(rows.length)} lines`, "good") : state(`Broken at line ${a.broken_at}`, "bad")), facts([["Digest of the last line", mono(a.last)]]), h("p", { class: "soft" }, "Keep that digest somewhere else from time to time: then nobody can take lines off the end either."),
    h("p", null, h("label", null, "Find", h("input", { type: "search", oninput: e => show(e.target.value), style: { "max-width": "340px" } }))), box,
  ];
}
async function rulesForm(live) {
  const { rules, known } = await get("/rules");
  const shown = k => known[k].means[0].toUpperCase() + known[k].means.slice(1);
  if (!may("admin")) return facts(Object.keys(known).map(k => [shown(k), rules[k] === undefined ? "no rule" : String(rules[k] === true ? "yes" : rules[k])]));
  return form(Object.entries(known).map(([k, x]) => (x.kind === "bool" ? { name: k, label: shown(k), kind: "tick", value: !!rules[k] } : { name: k, label: shown(k), kind: "number", min: 1, value: rules[k], help: "Empty for no rule" })), "Save the rules", async t => {
    for (const [k, x] of Object.entries(known)) { const was = rules[k], is = t[k]; if ((was || undefined) !== (is || undefined)) await send("PUT", `/rules/${at(k)}`, { value: is ? (x.kind === "bool" ? "on" : String(is)) : "off" }); }
    say("Saved. Every new job follows them."); live.again();
  });
}
const theme = () => form([{ name: "theme", label: "Colours", kind: "pick", none: "as this computer", options: [["light", "light"], ["dark", "dark"]], value: localStorage.getItem("theme") || "" }], "Use them", async t => { if (t.theme) localStorage.setItem("theme", t.theme); else localStorage.removeItem("theme"); paint(); });
export function paint() { const t = localStorage.getItem("theme"); if (t) document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme; dispatchEvent(new Event("theme")); }
export async function settings(_, live) {
  return [
    top("Settings", "Rules that hold for every policy and every person here."),
    h("h2", null, "The organisation’s rules"), await rulesForm(live),
    h("h2", null, "Single sign-on"), h("p", null, door.sso ? state("On: people with an account of the organisation and an email under Team can sign in", "good") : state("Off: people sign in with their own token")), h("p", { class: "soft" }, "It is set where the service runs, as it needs a secret:"), h("pre", null, "nobody sso set https://accounts.example.com CLIENT_ID < client.secret\nnobody serve --policies policies --url https://nobody.example.com"),
    h("h2", null, "Keeping and restoring"), h("p", null, "Journals, signed files, the log and who may do what can be kept elsewhere, and brought back:"), h("pre", null, "nobody records backup --out nobody-backup.tar.gz\nnobody records restore nobody-backup.tar.gz"),
    h("h2", null, "This browser"), theme(),
  ];
}

// Who you are

export async function account() {
  const m = door.me;
  return [
    top(m.name, `${m.role}: ${ROLES[m.role] || ""}`, act("Sign out", async () => { if (!door.token) await send("POST", "/sign-out"); sessionStorage.removeItem("token"); door.token = ""; door.me = null; location.hash = "#/sign-in"; location.reload(); })),
    facts([["May", list(m.may)], ["Projects", m.projects ? list(m.projects) : "all"], ["Access ends", m.until ? `${when(m.until)} (${left(m.until)})` : "not by itself"], ["Signed in with", door.token ? "a token, which this tab forgets when it is closed" : "the organisation’s account, for 8 hours"]]),
    h("h2", null, "This browser"), theme(),
  ];
}
/** Until the page is loaded again: somebody has just joined, and their token is shown. */
let fresh = false;
export async function signIn(_, live) {
  const enter = async token => { door.token = token; try { door.me = await get("/me"); } catch (e) { door.token = ""; throw e.status === 401 ? new Error("That token opens nothing here. It may be over, or taken away.") : e; } sessionStorage.setItem("token", token); location.hash = may("read") ? "#/overview" : "#/workspaces"; };
  const out = h("div");
  return [
    top("Sign in", "To this service, on the machine where it runs."),
    door.sso && [h("p", null, h("a", { class: "button main", href: "/sign-in" }, "Sign in with your organisation")), h("h2", null, "Or with a token")],
    form([{ name: "token", label: "Token", kind: "secret", need: true, wide: true, help: "For who runs the service: in the file api.token in ~/.nobody" }], "Sign in", async t => { await enter(t.token); }),
    h("h2", null, "You were invited"), form([{ name: "code", label: "The code you were given", need: true, wide: true }], "Join", async t => { const r = await send("POST", "/v1/join", { code: t.code }); await enter(r.token); fresh = true; location.hash = "#/joined"; }), out,
  ];
}
export async function joined() {
  return [top(`Welcome, ${door.me.name}`, `You are here as ${door.me.role}: ${ROLES[door.me.role]}.`), fresh && shownOnce(door.token, "service"), fresh && h("p", null, "Keep it in your password manager: it is how you sign in next time, and it is not stored here."), go(may("read") ? "overview" : "workspaces", "Go on", "button main")];
}
/** What is done and what is next, from what is really there. */
export async function welcome() {
  const [{ policies }, env, jobs, people, { rules }] = await Promise.all([get("/policies"), get("/environments"), made(), maybe("/people"), get("/rules")]);
  const steps = [
    [env.environments.length, "Tell Nobody which machine", "It looks at what virtax runs on this host. Nothing is changed.", "environments", "Look for machines"],
    [policies.some(p => !p.wrong), "Write a privacy policy", "It lists the customer fields. Nobody can look for ones that you forgot.", "policies", "Policies"],
    [jobs.some(j => j.result === "verified"), "Make the first copy", "About two minutes, and you can watch every step.", "create", "Make a copy"],
    [jobs.some(j => (j.approved_by || []).length) || Object.keys(rules).length, "Decide the organisation’s rules", "Such as whether another person approves each copy, and how long one lives.", "organisation", "Set the rules"],
    [(people?.people || []).length, "Invite your team", "Each with a role, and only for their projects.", "team", "Team"],
  ], next = steps.findIndex(s => !s[0]);
  return [top("Set it up", next < 0 ? "All done." : `${steps.filter(s => s[0]).length} of ${steps.length} done.`), h("ol", { class: "steps" }, steps.map(([done, t, w, to, what], i) => h("li", { class: done ? "done" : "" }, h("i", { "aria-hidden": "true" }), h("div", null, h("strong", null, t), done ? h("span", { class: "good" }, " done") : null, h("p", null, w)), go(to, what, i === next ? "button main" : "button"))))];
}
export async function organisation(_, live) {
  return [top("Organisation setup", "These hold for every policy, whoever writes it. A policy that is less strict is refused before anything is copied."), await rulesForm(live), h("h2", null, "Then"), h("div", { class: "row" }, go("team", "Invite the team", "button"), go("policies", "Write policies", "button"), go("automation", "Have copies made by themselves", "button"))];
}
export { ROLES };
