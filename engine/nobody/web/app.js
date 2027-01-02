import { $, door, get, h, keeping, may, say } from "./kit.js";
import * as p from "./pages.js";
import { docs } from "./docs.js";

// Address, title, page, the right it needs, and under which heading it stands.
const PAGES = [
  ["", "Nobody", p.landing, null, ""], ["sign-in", "Sign in", p.signIn, null, ""], ["docs", "Documentation", docs, null, "Start"],
  ["overview", "Overview", p.overview, "read", "Start"], ["welcome", "Set it up", p.welcome, "make", "Start"], ["joined", "Welcome", p.joined, "me", ""],
  ["environments", "Environments", p.environments, "read", "Environments"], ["captures", "Capture history", p.captures, "read", "Environments"],
  ["create", "Make a copy", p.create, "make", "Sanitisation"], ["live", "Live pipeline", p.live, "read", "Sanitisation"], ["memory", "Memory inspector", p.memory, "read", "Sanitisation"], ["storage", "Storage inspector", p.storage, "read", "Sanitisation"], ["database", "Database inspector", p.database, "read", "Sanitisation"],
  ["verify", "Verification centre", p.verify, "read", "Proof"], ["state", "State comparison", p.states, "read", "Proof"], ["bug", "Bug preservation", p.bug, "read", "Proof"], ["adversarial", "Adversarial testing", p.adversarial, "read", "Proof"], ["evidence", "Evidence", p.evidence, "read", "Proof"],
  ["library", "Environment library", p.library, "read", "Use"], ["workspaces", "Workspaces", p.workspaces, "work", "Use"], ["incidents", "Incidents", p.incidents, "incident", "Use"],
  ["policies", "Privacy policies", p.policies, "read", "Control"], ["automation", "Automation", p.automation, "read", "Control"], ["integrations", "Integrations", p.integrations, "read", "Control"], ["resources", "Resources", p.resources, "read", "Control"],
  ["team", "Team", p.team, "audit", "Organisation"], ["audit", "Audit log", p.audit, "audit", "Organisation"], ["organisation", "Organisation setup", p.organisation, "admin", "Organisation"], ["settings", "Settings", p.settings, "read", "Organisation"], ["account", "Account", p.account, "me", "Organisation"],
];
const two = { environments: [p.environments, p.environment], library: [p.library, p.copy] };
let turn = 0, ends = [];

function nav(here) {
  const shown = PAGES.filter(([, , , right, part]) => part && (!right || may(right)));
  $("nav").replaceChildren(...[...new Set(shown.map(x => x[4]))].flatMap(part => [h("h2", null, part), ...shown.filter(x => x[4] === part).map(x => h("a", { href: "#/" + x[0], "aria-current": x[0] === here ? "page" : null }, x[1]))]), ...(door.me ? [] : [h("h2", null, "You"), h("a", { href: "#/sign-in", "aria-current": here === "sign-in" ? "page" : null }, "Sign in")]));
  $("nav").classList.remove("open"); $("menu").setAttribute("aria-expanded", "false");
}

async function show(again) {
  const mine = ++turn, main = $("main");
  ends.forEach(f => f()); ends = [];
  let args = [];
  try { args = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent); } catch { /* an address that nothing wrote */ }
  const name = args.shift() || "", page = PAGES.find(x => x[0] === name), alive = () => mine === turn;
  nav(name);
  const put = (...what) => alive() && main.replaceChildren(...what.flat(9).filter(Boolean));
  document.title = (page ? page[1] : "Not found") + (name ? ", Nobody" : ": production, with nobody in it");
  if (!page) return put(h("h1", null, "There is no such page"), h("p", null, h("a", { href: "#/" }, "Go to the beginning")));
  if (page[3] && !door.me) { sessionStorage.setItem("to", location.hash); location.hash = "#/sign-in"; return; }
  if (page[3] && !may(page[3])) return put(h("h1", null, page[1]), h("p", null, `Your role, ${door.me.role}, cannot see this page. An administrator can change that under Team.`));
  const live = { alive, end: f => ends.push(f), again: () => alive() && show(true), every: (ms, f) => { let busy = false; const t = setInterval(async () => { if (busy || !alive() || document.hidden) return; busy = true; try { await f(); } catch (e) { say(e.message, true); } busy = false; }, ms); ends.push(() => clearInterval(t)); } };
  const slow = setTimeout(() => !again && put(h("p", { class: "loading", role: "status" }, "Reading…")), 250);
  try {
    const does = two[name] ? two[name][args.length ? 1 : 0] : page[2], got = await does(args, live);
    clearTimeout(slow);
    const y = scrollY;
    if (again) { keeping(main, () => put(got)); return scrollTo(0, y); }
    put(got);
    if (alive()) { scrollTo(0, 0); main.focus({ preventScroll: true }); }
  } catch (e) {
    clearTimeout(slow);
    if (!alive()) return;
    if (e.status === 401) { door.me = null; door.token = ""; sessionStorage.removeItem("token"); location.hash = "#/sign-in"; return say("You are signed out.", true); }
    put(h("h1", null, page[1]), h("div", { class: "error", role: "alert" }, h("p", null, e.message)), h("button", { type: "button", onclick: () => show() }, "Try again"));
  }
}

$("menu").onclick = () => $("menu").setAttribute("aria-expanded", String($("nav").classList.toggle("open")));
document.querySelector(".skip").onclick = e => { e.preventDefault(); $("main").focus(); };
addEventListener("hashchange", () => show());
p.paint();
try { door.sso = (await (await fetch("/v1/door")).json()).sso; } catch { /* said by the page itself */ }
if (door.token || door.sso) try { door.me = await get("/me"); } catch { door.token = ""; sessionStorage.removeItem("token"); }
if (door.me && !door.token && ["", "#", "#/", "#/sign-in"].includes(location.hash)) location.hash = may("read") ? "#/overview" : "#/workspaces";
show();
