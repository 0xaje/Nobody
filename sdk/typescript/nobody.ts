// Nobody's HTTP API from Node 22.18 or newer, which runs this file as it is. No other packages.
//   const api = new Nobody(token);
//   const job = await api.wait((await api.make("shop", "monday")).job, console.log);
//   if (job.released) await api.open(job.job);

import { createHmac, timingSafeEqual } from "node:crypto";

export type Stage = { stage: string; state: string; seconds?: number };
export type Result = "running" | "verified" | "refused" | "inconclusive" | "interrupted" | "opened" | "closed";
export type Job = {
  job: string; what: string; result: Result; released: boolean; proof: boolean; stages: Stage[];
  source?: string; began?: string; why?: string; group?: string; removed?: string; cleared?: boolean;
};
export type Policy = { name: string; source?: string; fields?: string[]; credentials?: number; digest?: string; wrong?: string };
export type Verdict = { genuine: boolean; release: boolean; why: string[] };

/** The service said no. `status` is HTTP's. */
export class NobodyError extends Error {
  status: number;
  constructor(status: number, why: string) {
    super(why);
    this.status = status;
  }
}

/** The message in a webhook, if Nobody signed it less than five minutes ago. Or an Error. `body` is the text as it came, before
 *  any parsing. Remember the header webhook-id: the same message may come twice. */
export function webhook(secret: string, headers: Record<string, string | undefined>, body: string, now = Date.now() / 1000): { type: string; data: Record<string, unknown> } {
  const id = headers["webhook-id"] ?? "", at = headers["webhook-timestamp"] ?? "";
  if (!/^[0-9]{1,12}$/.test(at) || Math.abs(now - Number(at)) > 300) throw new Error("an old message, or none of Nobody's");
  const good = createHmac("sha256", Buffer.from(secret.replace(/^whsec_/, ""), "base64")).update(`${id}.${at}.${body}`).digest();
  const given = (headers["webhook-signature"] ?? "").split(" ").filter((s) => s.startsWith("v1,")).map((s) => Buffer.from(s.slice(3), "base64"));
  if (!given.some((s) => s.length === good.length && timingSafeEqual(s, good))) throw new Error("not signed with this secret");
  return JSON.parse(body);
}

export class Nobody {
  #token: string;
  #url: string;
  constructor(token: string, url = "http://127.0.0.1:8765") {
    this.#token = token;
    this.#url = url.replace(/\/+$/, "");
  }

  async #ask(method: string, path: string, body?: object, key?: string): Promise<Response> {
    const headers: Record<string, string> = { Authorization: `Bearer ${this.#token}` };
    if (key) headers["Idempotency-Key"] = key;
    const got = await fetch(this.#url + path, { method, headers, body: body && JSON.stringify(body) });
    if (got.ok) return got;
    const said = (await got.json().catch(() => ({}))) as { error?: string };
    throw new NobodyError(got.status, said.error ?? `HTTP ${got.status}`);
  }

  async #json<T>(method: string, path: string, body?: object, key?: string): Promise<T> {
    return (await (await this.#ask(method, path, body, key)).json()) as T;
  }

  #name(name: string): string {
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$/.test(name)) throw new TypeError("not a name");
    return name;
  }

  #job(job: string, rest = ""): string {
    if (!/^job-[0-9a-f]{10}$/.test(job)) throw new TypeError("not the name of a job");
    return `/v1/jobs/${job}${rest}`;
  }

  async me(): Promise<{ name: string; role: string; until: number | null; may: string[] }> {
    return this.#json("GET", "/v1/me");
  }
  async policies(): Promise<Policy[]> {
    return (await this.#json<{ policies: Policy[] }>("GET", "/v1/policies")).policies;
  }
  async jobs(): Promise<Omit<Job, "stages">[]> {
    return (await this.#json<{ jobs: Omit<Job, "stages">[] }>("GET", "/v1/jobs")).jobs;
  }
  /** Starts a job. The same key gives the same job, so it is safe to ask again. */
  make(policy: string, key?: string, more: { name?: string; capture?: string; incident?: string } = {}): Promise<{ job: string }> {
    return this.#json("POST", "/v1/jobs", { policy, ...more }, key);
  }
  async job(job: string): Promise<Job> {
    return this.#json("GET", this.#job(job));
  }
  /** Until the job has ended. A job that ended is not always one that was released: look at `released`. */
  async wait(job: string, progress?: (stage: string) => void, seconds = 1800): Promise<Job> {
    const until = Date.now() + seconds * 1000;
    let told = 0;
    for (;;) {
      const now = await this.job(job);
      const done = now.stages.filter((s) => s.state !== "running");
      if (progress) for (const one of done.slice(told)) progress(one.stage);
      told = done.length;
      if (now.result !== "running") return now;
      if (Date.now() > until) throw new Error(`${job} still runs after ${seconds} seconds`);
      await new Promise((go) => setTimeout(go, 1000));
    }
  }
  async cancel(job: string): Promise<{ job: string; result: string }> {
    return this.#json("DELETE", this.#job(job));
  }
  async verify(job: string): Promise<Verdict> {
    return this.#json("GET", this.#job(job, "/verify"));
  }
  async proof(job: string): Promise<Uint8Array> {
    return new Uint8Array(await (await this.#ask("GET", this.#job(job, "/proof"))).arrayBuffer());
  }
  async report(job: string): Promise<string> {
    return (await this.#ask("GET", this.#job(job, "/report"))).text();
  }
  /** A sealed machine from the job's copy. Close it with the `job` that this answers. */
  async open(job: string): Promise<{ opened: string; job: string }> {
    return this.#json("POST", this.#job(job, "/open"));
  }
  async close(job: string): Promise<{ closed: string; left: string[] }> {
    return this.#json("POST", this.#job(job, "/close"));
  }
  /** By another person than who had the copy made. */
  async approve(job: string): Promise<{ job: string; person: string; at: number }> {
    return this.#json("POST", this.#job(job, "/approve"));
  }
  async audit(): Promise<{ whole: boolean; broken_at: number | null; last: string; entries: { at: number; person: string; did: string; to: string; came: string }[] }> {
    return this.#json("GET", "/v1/audit");
  }
  async revoke(job: string): Promise<{ revoked: string }> {
    return this.#json("POST", this.#job(job, "/revoke"));
  }
  // generated by sdk/generate.py
  /** One policy: its text, whether it can be used, and what it asks for. */
  async policy(name: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/policies/${this.#name(name)}`);
  }
  /** Write a policy, when it is right. It can name only scripts that are in the folder already. */
  async setPolicy(name: string, body: { text: string }): Promise<Record<string, unknown>> {
    return this.#json("PUT", `/v1/policies/${this.#name(name)}`, body);
  }
  /** What is new and what is gone in the second. */
  async policyCompare(name: string, name2: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/policies/${this.#name(name)}/compare/${this.#name(name2)}`);
  }
  /** Look through a throwaway copy of its source for personal data, secrets and logs that it does not list. */
  async detectPolicy(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/policies/${this.#name(name)}/detect`);
  }
  /** The organisation's rules for every policy. */
  async rules(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/rules");
  }
  /** Set a rule: on, off or a number. */
  async setRule(name: string, body: { value: string }): Promise<Record<string, unknown>> {
    return this.#json("PUT", `/v1/rules/${this.#name(name)}`, body);
  }
  /** The machines that Nobody knows of. */
  async environments(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/environments");
  }
  /** Add one. The machine itself is not touched. */
  async addEnvironment(body: { name: string; source?: string; stage?: string; project?: string; owner?: string; policy?: string; notes?: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", "/v1/environments", body);
  }
  /** How it is, how it was, and all that was made from it. */
  async environment(name: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/environments/${this.#name(name)}`);
  }
  /** Change what is known of it. */
  async setEnvironment(name: string, body: { source?: string; stage?: string; project?: string; owner?: string; policy?: string; notes?: string } = {}): Promise<Record<string, unknown>> {
    return this.#json("PUT", `/v1/environments/${this.#name(name)}`, body);
  }
  /** Forget it. The machine itself is not touched. */
  async removeEnvironment(name: string): Promise<Record<string, unknown>> {
    return this.#json("DELETE", `/v1/environments/${this.#name(name)}`);
  }
  /** Ask the machine how it is now, and what runs in it. */
  async lookEnvironment(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/environments/${this.#name(name)}/look`);
  }
  /** What virtax runs here, known or not. */
  async machines(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/machines");
  }
  /** What is done by itself, and how it went. */
  async schedules(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/schedules");
  }
  /** Have something done by itself: make, capture, regress, fixes, expire, recover, look, renew, comply. */
  async addSchedule(body: { name: string; what: string; when: string; policy?: string; source?: string; retries?: number; priority?: number }): Promise<Record<string, unknown>> {
    return this.#json("POST", "/v1/schedules", body);
  }
  /** Remove a schedule. */
  async removeSchedule(name: string): Promise<Record<string, unknown>> {
    return this.#json("DELETE", `/v1/schedules/${this.#name(name)}`);
  }
  /** Not until it is resumed. */
  async pauseSchedule(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/schedules/${this.#name(name)}/pause`);
  }
  /** Go on. */
  async resumeSchedule(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/schedules/${this.#name(name)}/resume`);
  }
  /** Do it at the next moment. */
  async nowSchedule(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/schedules/${this.#name(name)}/now`);
  }
  /** The same as a PDF. */
  async jobPdf(job: string): Promise<Uint8Array> {
    return new Uint8Array(await (await this.#ask("GET", `/v1/jobs/${this.#name(job)}/pdf`)).arrayBuffer());
  }
  /** What the signed file says, and what nobody-proof says of it. */
  async jobEvidence(job: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/jobs/${this.#name(job)}/evidence`);
  }
  /** Attacks on Nobody's own defences, and whether they stood. */
  async challenges(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/challenges");
  }
  /** Attack the checker with invented values, and a job's signed file if one is named. */
  async addChallenge(body: { job?: string } = {}): Promise<Record<string, unknown>> {
    return this.#json("POST", "/v1/challenges", body);
  }
  /** Its memory page by page, before and after: what holds anything, where values were, and whose pages they are. */
  async jobMap(job: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/jobs/${this.#name(job)}/map`);
  }
  /** A page about the last 30 days: copies, approvals, security events, who may do what. */
  async records(): Promise<Uint8Array> {
    return new Uint8Array(await (await this.#ask("GET", "/v1/records")).arrayBuffer());
  }
  /** Who may use this, as what, and which projects each sees. */
  async people(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/people");
  }
  /** Invite somebody, which answers a code for them, or add a service, which answers its token. Either is shown once. */
  async addPerson(body: { name: string; role: string; projects?: string[]; days?: number; email?: string; service?: boolean }): Promise<Record<string, unknown>> {
    return this.#json("POST", "/v1/people", body);
  }
  /** Another role, other projects, or access for so many days from now. */
  async setPerson(name: string, body: { role?: string; projects?: string[]; all_projects?: boolean; days?: number } = {}): Promise<Record<string, unknown>> {
    return this.#json("PUT", `/v1/people/${this.#name(name)}`, body);
  }
  /** Take somebody's access away, at once. */
  async removePerson(name: string): Promise<Record<string, unknown>> {
    return this.#json("DELETE", `/v1/people/${this.#name(name)}`);
  }
  /** Which programs are told what happens, by the host alone. Only the command adds one. */
  async hooks(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/hooks");
  }
  /** What every job found, oldest first. */
  async history(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/history");
  }
  /** The last job of each source against the verified one before it. */
  async regressions(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/regressions");
  }
  /** The second job against the first: what was checked less well, and what is new. */
  async jobCompare(job: string, job2: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/jobs/${this.#name(job)}/compare/${this.#name(job2)}`);
  }
  /** The library of verified copies, newest first. */
  async copies(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/copies");
  }
  /** One copy by its job, name or source, with where it comes from and what came from it. */
  async copy(name: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/copies/${this.#name(name)}`);
  }
  /** Name a copy, or give it tags to find it by. */
  async setCopy(name: string, body: { called?: string; tags?: string[] } = {}): Promise<Record<string, unknown>> {
    return this.#json("PUT", `/v1/copies/${this.#name(name)}`, body);
  }
  /** Archive a copy: it is removed, and its signed file stays. */
  async removeCopy(name: string): Promise<Record<string, unknown>> {
    return this.#json("DELETE", `/v1/copies/${this.#name(name)}`);
  }
  /** Machines kept as they were, sealed, to be cleaned. */
  async captures(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/captures");
  }
  /** Keep a machine as it is now. It holds customer data, and only a job can use it. */
  async addCapture(body: { name: string; source: string; hours?: number; incident?: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", "/v1/captures", body);
  }
  /** Ask virtax whether it still has it whole. */
  async checkCapture(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/captures/${this.#name(name)}/check`);
  }
  /** Remove a capture. */
  async removeCapture(name: string): Promise<Record<string, unknown>> {
    return this.#json("DELETE", `/v1/captures/${this.#name(name)}`);
  }
  /** One's own workspaces and those shared with one; an operator sees all. */
  async workspaces(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/workspaces");
  }
  /** A sealed machine of one's own from a verified copy, which is read again first. */
  async addWorkspace(body: { name: string; copy: string; owner?: string; agent?: boolean; hours?: number; cpus?: number; memory?: number }): Promise<Record<string, unknown>> {
    return this.#json("POST", "/v1/workspaces", body);
  }
  /** One workspace with what was done in it. */
  async workspace(name: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/workspaces/${this.#name(name)}`);
  }
  /** Remove a workspace with all it saved. */
  async removeWorkspace(name: string): Promise<Record<string, unknown>> {
    return this.#json("DELETE", `/v1/workspaces/${this.#name(name)}`);
  }
  /** A line for its shell, which begins in the folder where the last one ended. */
  async runWorkspace(name: string, body: { script: string; seconds?: number }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/run`, body);
  }
  /** Write a file in it. */
  async writeWorkspace(name: string, body: { path: string; base64: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/write`, body);
  }
  /** Read a file from it. */
  async readWorkspace(name: string, body: { path: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/read`, body);
  }
  /** Whether the app works in it, and the bug is there. */
  async checkWorkspace(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/check`);
  }
  /** Put its memory away. */
  async sleepWorkspace(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/sleep`);
  }
  /** Wake it as it was. */
  async wakeWorkspace(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/wake`);
  }
  /** Keep it as it is now, under a label. */
  async saveWorkspace(name: string, body: { label: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/save`, body);
  }
  /** As it was when it was saved. */
  async backWorkspace(name: string, body: { label: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/back`, body);
  }
  /** A second one, as this one is now. */
  async cloneWorkspace(name: string, body: { to: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/clone`, body);
  }
  /** Let somebody else use it. */
  async shareWorkspace(name: string, body: { person: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/share`, body);
  }
  /** Not any more. */
  async unshareWorkspace(name: string, body: { person: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/unshare`, body);
  }
  /** More or fewer processors and MiB of memory, up to what its source had. */
  async sizeWorkspace(name: string, body: { cpus?: number; memory?: number } = {}): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/size`, body);
  }
  /** Programs of Nobody's in place of outside services, such as smtp.example.com:25=mail: they take all and send nothing on. */
  async standinWorkspace(name: string, body: { services: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/standin`, body);
  }
  /** What the app sent to the stand-ins, and what it tries to reach in vain. */
  async workspaceTraffic(name: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/workspaces/${this.#name(name)}/traffic`);
  }
  /** Let it reach the outside, or seal it again. Operators only, and never an agent's. */
  async onlineWorkspace(name: string, body: { on: boolean }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/workspaces/${this.#name(name)}/online`, body);
  }
  /** Proposed fixes and how each did; an agent sees its own. */
  async fixes(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/fixes");
  }
  /** Propose a fix: a script that changes the app in a machine. */
  async addFix(body: { name: string; copy: string; script: string; workspace?: string; incident?: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", "/v1/fixes", body);
  }
  /** One fix with its script. */
  async fix(name: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/fixes/${this.#name(name)}`);
  }
  /** Remove a fix. */
  async removeFix(name: string): Promise<Record<string, unknown>> {
    return this.#json("DELETE", `/v1/fixes/${this.#name(name)}`);
  }
  /** Try it, beside others, each in a fresh machine that has the bug. */
  async tryFix(name: string, body: { others?: string[] } = {}): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/fixes/${this.#name(name)}/try`, body);
  }
  /** Accept a fix that was tried and works. Nothing is changed in production. */
  async acceptFix(name: string, body: { why?: string } = {}): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/fixes/${this.#name(name)}/accept`, body);
  }
  /** Reject a fix. */
  async rejectFix(name: string, body: { why?: string } = {}): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/fixes/${this.#name(name)}/reject`, body);
  }
  /** Every incident. */
  async incidents(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/incidents");
  }
  /** Open an incident. */
  async addIncident(body: { name: string; title: string; source?: string; policy?: string; issue?: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", "/v1/incidents", body);
  }
  /** One incident with its copies, fixes, files and notes. */
  async incident(name: string): Promise<Record<string, unknown>> {
    return this.#json("GET", `/v1/incidents/${this.#name(name)}`);
  }
  /** Add to its story. */
  async noteIncident(name: string, body: { text: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/incidents/${this.#name(name)}/note`, body);
  }
  /** Who looks into it. */
  async assignIncident(name: string, body: { person: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/incidents/${this.#name(name)}/assign`, body);
  }
  /** A clean copy that shows it. */
  async copyIncident(name: string, body: { job: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/incidents/${this.#name(name)}/copy`, body);
  }
  /** open, fixed or archived. */
  async stateIncident(name: string, body: { state: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/incidents/${this.#name(name)}/state`, body);
  }
  /** Try all its fixes side by side. */
  async compareIncident(name: string): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/incidents/${this.#name(name)}/compare`);
  }
  /** A log or a trace. What looks personal in it is counted, and then only few may read it. */
  async attachIncident(name: string, body: { file: string; base64: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/incidents/${this.#name(name)}/attach`, body);
  }
  /** One of its files. */
  async readIncident(name: string, body: { file: string }): Promise<Record<string, unknown>> {
    return this.#json("POST", `/v1/incidents/${this.#name(name)}/read`, body);
  }
  /** A zip without anything that looks personal. */
  async exportIncident(name: string): Promise<Uint8Array> {
    return new Uint8Array(await (await this.#ask("POST", `/v1/incidents/${this.#name(name)}/export`)).arrayBuffer());
  }
  /** What is used, and what may be. */
  async resources(): Promise<Record<string, unknown>> {
    return this.#json("GET", "/v1/resources");
  }
  /** Change a limit. */
  async setLimit(name: string, body: { most: number }): Promise<Record<string, unknown>> {
    return this.#json("PUT", `/v1/limits/${this.#name(name)}`, body);
  }
  // end
}
