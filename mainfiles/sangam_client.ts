/**
 * sangam_client.ts — TypeScript SDK shape (P8-MISC-1, C22).
 *
 * Dependency-free (global fetch), no build step required to read or
 * copy into a project. Auth: a personal API token (chat scope to
 * chat, notify scope to notify, read scope to list). The token is
 * only ever sent to the configured Sangam URL.
 */
export interface SangamClientOptions {
  baseUrl?: string;
  token?: string;
}

export interface ChatResult {
  text: string;
  model: string | null;
  usage: unknown;
}

export class SangamError extends Error {
  constructor(public status: number, body: string) {
    super(`HTTP ${status}: ${body.slice(0, 300)}`);
  }
}

export class SangamClient {
  private baseUrl: string;
  private token: string;

  constructor(options: SangamClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? "http://127.0.0.1:8001").replace(/\/$/, "");
    this.token = options.token ?? "";
  }

  private async request(path: string, body?: unknown): Promise<any> {
    const resp = await fetch(`${this.baseUrl}${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        "Content-Type": "application/json",
        ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await resp.text();
    if (!resp.ok) throw new SangamError(resp.status, text);
    return text ? JSON.parse(text) : {};
  }

  async health(): Promise<any> {
    return this.request("/health");
  }

  async models(): Promise<any[]> {
    const data = await this.request("/v1/models");
    return data.data ?? [];
  }

  async chat(prompt: string, opts: {
    model?: string; effort?: string; temperature?: number; seed?: number;
    messages?: Array<{ role: string; content: string }>;
  } = {}): Promise<ChatResult> {
    const raw = await this.request("/v1/chat/completions", {
      model: opts.model ?? "auto",
      messages: opts.messages ?? [{ role: "user", content: prompt }],
      ...(opts.effort ? { reasoning_effort: opts.effort } : {}),
      ...(opts.temperature !== undefined ? { temperature: opts.temperature } : {}),
      ...(opts.seed !== undefined ? { seed: opts.seed } : {}),
    });
    return {
      text: raw.choices?.[0]?.message?.content ?? "",
      model: raw.model ?? null,
      usage: raw.usage ?? null,
    };
  }

  async notify(title: string, message = "", priority = 5): Promise<any> {
    return this.request("/api/notify", {
      title, message, source: "ts-sdk", priority,
    });
  }

  async doctor(): Promise<any> {
    return this.request("/api/system/doctor");
  }
}
