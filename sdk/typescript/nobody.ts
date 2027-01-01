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
  make(policy: string, key?: string): Promise<{ job: string }> {
    return this.#json("POST", "/v1/jobs", { policy }, key);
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
  // end
}
