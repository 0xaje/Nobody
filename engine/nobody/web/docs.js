// The documentation. What a request takes and answers comes from the service itself.
import { door, h, mono, table, top } from "./kit.js";
import { ROLES } from "./pages.js";

const code = (...lines) => h("pre", null, lines.join("\n"));
const P = (...x) => h("p", null, ...x), H = x => h("h2", null, x);
export const POLICY = `version: 1
source: shop-prod
database: {kind: postgres, name: app, user: app}
fields: [customers.email, customers.name]
detect: [email, phone, card, name, iban, ssn, address, birth]   # one that is found and not listed stops the job
checks:
  health: checks/health.sh
  bug: checks/bug.sh
  also: [checks/orders-add-up.sh]    # must pass in the source and in the copy
  same: [checks/count-rows.sh]       # must say the same in both
drop: [/var/backups/app.sql.gz]      # removed from the copy, and overwritten
keep: [/usr/local/bin/postgres]      # must still be the same processes
require: {separate_from_source: true}
expires_after: 24h
`;
const PARTS = {
  start: ["Begin", () => [
    P("Nobody runs on the host where virtax runs. It copies a machine while it runs, cleans the copy, and has another program check the result."),
    H("1. Write a policy"), code("nobody policy new postgres shop-prod --out privacy.yaml", "nobody policy check privacy.yaml", "nobody detect shop-prod --policy privacy.yaml"),
    H("2. Write two small checks"), P("The health check answers 0 when the app works. The bug’s check prints present or absent. Both run inside a copy, never in production."),
    H("3. Make a copy"), code("nobody make shop-prod --policy privacy.yaml --bug checks/bug.sh"),
    P("It ends with 0 when a copy was released, 1 when it was refused, and 3 when something could not be read. Only 0 is a pass."),
    H("4. Work in it"), code("nobody workspace new mine --from shop-prod", "nobody workspace shell mine"),
  ]],
  how: ["How it works", () => [
    P("The steps run in this order, and the first that fails ends the job with nothing released."),
    table([["Step", r => r[0]], ["What it does", r => r[1]]], [["Capture", "virtax copies memory and disks at one moment. The source goes on running."], ["Read what must go", "A second fork, thrown away after, is asked for every value of each listed field, old versions of rows included."], ["Seal", "The copy gets no network, and the ways out are tried."], ["Clean", "Values are replaced by invented ones of the same length, in the memory of every program while all are held still, and in files. Free memory and free disk space are cleared."], ["Stand apart", "Memory and disks are written anew, so that the copy does not depend on production’s layers."], ["Check", "A program in another language, which shares no search code with the cleaner, reads every page from outside."], ["Try the bug", "In the finished copy."], ["Sign", "One file names the exact copy, what was checked and what was not."]]),
    H("Who can say that a copy is good"), P("Not the cleaner. The engine asks the checker, and a fourth program signs and judges the record. Unread, unknown, missing or interrupted means not released."),
  ]],
  policy: ["Policies", () => [
    P("A policy is one YAML file. Keys that it does not know are refused, so that a typing mistake cannot switch a check off."),
    h("pre", null, POLICY),
    P("With ", h("code", null, "extends: base.yaml"), " it takes over another policy and can only add to it."),
  ]],
  commands: ["Commands", () => [
    table([["Command", r => mono(r[0])], ["What it does", r => r[1]]], [["nobody make", "a copy"], ["nobody detect", "looks for personal data that a policy does not list"], ["nobody proof verify FILE", "judges a signed file"], ["nobody report FILE --out X.pdf", "a page or a PDF from a signed file"], ["nobody open FILE", "a sealed machine from a copy, which is read again first"], ["nobody copy", "the library: list, show, name, tag, archive"], ["nobody workspace", "machines to work in"], ["nobody fix", "proposes, tries and accepts fixes"], ["nobody incident", "what went wrong, and what was done"], ["nobody capture", "keeps a machine as it is"], ["nobody env", "the machines that Nobody knows of"], ["nobody schedule", "what is done by itself"], ["nobody policy", "checks, compares and writes policies, and the organisation’s rules"], ["nobody challenge", "attacks Nobody’s own defences"], ["nobody regress", "the last job of each machine against the one before"], ["nobody person", "who may do what"], ["nobody records", "reports, backups and several services’ logs together"], ["nobody hook", "tells other programs what happened"], ["nobody resources", "what is used, and limits"]]),
    P("Each explains itself with ", h("code", null, "--help"), ", and answers JSON with ", h("code", null, "--json"), "."),
  ]],
  api: ["Requests", async () => {
    const d = await (await fetch("/v1/openapi.json")).json(), rows = Object.entries(d.paths).flatMap(([path, m]) => Object.entries(m).map(([method, x]) => ({ path, method: method.toUpperCase(), x })));
    const box = h("div"), show = q => box.replaceChildren(table([["", r => mono(r.method)], ["Path", r => mono(r.path)], ["What it does", r => r.x.summary || r.x.description], ["Takes", r => mono(Object.entries(r.x.requestBody?.content["application/json"].schema.properties || {}).map(([k]) => k + (r.x.requestBody.content["application/json"].schema.required.includes(k) ? "" : "?")).join(", "))]], rows.filter(r => JSON.stringify(r).toLowerCase().includes(q.toLowerCase())), "No request matches."));
    show("");
    return [P(`${rows.length} requests. Each needs the header `, h("code", null, "Authorization: Bearer TOKEN"), ". A name that ends in ? can be left out."), code(`curl -H "Authorization: Bearer $NOBODY_TOKEN" ${location.origin}/v1/jobs`), h("p", null, h("label", null, "Find", h("input", { type: "search", oninput: e => show(e.target.value), style: { "max-width": "340px" } }))), box];
  }],
  roles: ["Who may do what", () => [table([["Role", r => r[0]], ["May", r => r[1]]], Object.entries(ROLES)), P("Whoever makes a copy cannot approve it. Whoever proposes a fix cannot accept it. Somebody with projects sees only those.")]],
  agents: ["Programs that write code", () => [
    P("An agent gets a token with the role agent. It can make workspaces, work in them and propose fixes. It cannot see production, make a copy, approve anything or let a machine online."),
    code("nobody person add fixer --role agent --days 1 --service", "nobody workspace new try --from shop-prod --agent --for fixer"),
    P("A fix is a script. It is tried in a fresh machine that has the bug, and a person accepts it. Nothing is changed in production."),
  ]],
  limits: ["What is not checked", () => [
    P("Read this before you rely on a copy. The same list is in every signed file."),
    h("ul", null, ["Only values of listed fields and credentials are looked for. Other personal data is searched for by its looks, which can miss some.", "Compressed files are opened in the source’s fork, in the common formats. Encrypted ones are not.", "A value is looked for as UTF-8, UTF-16, base64, hexadecimal, URL-encoded and JSON-escaped text, and in no other form.", "Part of a value by itself is not reported, and very short values are counted and not looked for.", "With names that repeat between copies, whoever has the key can test whether a person they guess is among the customers.", "An invented phone number may happen to be somebody’s. No copy can reach the outside, so nobody is called.", "One host. Postgres, MySQL or MariaDB, SQLite and Redis.", "A signature shows that a file was not changed. It does not prove that the checks were right."].map(x => h("li", null, x))),
    P("Nobody makes no claim that a copy is anonymous under any law."),
  ]],
};
export async function docs([part = "start"]) {
  const one = PARTS[part] || PARTS.start;
  return [top("Documentation", door.me ? null : "You can read this without signing in."), h("nav", { class: "tabs", "aria-label": "Documentation" }, Object.entries(PARTS).map(([k, [t]]) => h("a", { href: `#/docs/${k}`, "aria-current": PARTS[k] === one ? "page" : null }, t))), ...[await one[1]()].flat()];
}
