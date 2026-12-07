import { addAbortListener } from "node:events";
import { env } from "../config/env";
import { readChatEvents } from "./chat-stream";

export const DEFAULT_SEARCH_MIN_PCT = 84;

export interface RecItem {
  origin?: string;
  crawl_license?: string;
  source_fetched_at?: string;
  item_id: number;
  title: string;
  type: string;
  category: string;
  description: string;
  topics: string;
  instructor: string;
  platform: string;
  link: string;
  level?: string;
  score?: number;
  tfidf_score?: number;
}

export interface SearchResult {
  results: RecItem[];
  display: string;
  note: string;
  corrected: boolean;
}

export interface ChatResult {
  response: string;
  recommendations: RecItem[];
  intent: string;
}

export interface Persona {
  uid: number;
  label: string;
}

export interface AgentStep {
  seq: number;
  tool: string;
  status: "succeeded" | "failed" | "timed_out" | "cancelled";
  duration_ms: number;
  summary: string;
  error_code: string;
}

export interface AgentEnvelope<T> {
  ok: boolean;
  result: T | null;
  error: { code: string; message: string; retryable: boolean } | null;
  steps: AgentStep[];
}

export class AgentHttpError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly retryable = false,
    public readonly steps: AgentStep[] = [],
  ) {
    super(message);
    this.name = "AgentHttpError";
  }
}

const DEFAULT_TIMEOUT = env.recommenderTimeoutMs ?? 15_000;
const CHAT_TIMEOUT = env.recommenderChatTimeoutMs ?? 240_000;
const AGENT_TIMEOUT = env.agentTimeoutMs ?? 90_000;

function forwarded(clientIp?: string): Record<string, string> {
  return clientIp ? { "X-Forwarded-For": clientIp } : {};
}

function requestDeadline(timeoutMs: number, parent?: AbortSignal) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (parent?.aborted) abort();
  const listener = parent && !parent.aborted ? addAbortListener(parent, abort) : undefined;
  const timer = setTimeout(abort, timeoutMs);
  return {
    signal: controller.signal,
    close() {
      clearTimeout(timer);
      listener?.[Symbol.dispose]();
      abort();
    },
  };
}

async function call<T>(path: string, init?: RequestInit, timeoutMs = DEFAULT_TIMEOUT, signal?: AbortSignal, clientIp?: string): Promise<T> {
  const request = requestDeadline(timeoutMs, signal);
  try {
    const res = await fetch(`${env.recommenderUrl}${path}`, {
      ...init,
      signal: request.signal,
      headers: { "Content-Type": "application/json", ...forwarded(clientIp), ...(init?.headers || {}) },
    });
    if (!res.ok) {
      throw new Error(`Recommender ${path} -> HTTP ${res.status}`);
    }
    return (await res.json()) as T;
  } finally {
    request.close();
  }
}

function post<T>(path: string, body: unknown, timeoutMs = DEFAULT_TIMEOUT, signal?: AbortSignal, clientIp?: string): Promise<T> {
  return call<T>(path, { method: "POST", body: JSON.stringify(body) }, timeoutMs, signal, clientIp);
}

async function agentPost<T>(path: string, body: unknown, signal?: AbortSignal, clientIp?: string): Promise<AgentEnvelope<T>> {
  const request = requestDeadline(AGENT_TIMEOUT, signal);
  try {
    const res = await fetch(`${env.recommenderUrl}${path}`, {
      method: "POST",
      body: JSON.stringify(body),
      signal: request.signal,
      headers: { "Content-Type": "application/json", ...forwarded(clientIp) },
    });
    const data = (await res.json().catch(() => null)) as AgentEnvelope<T> | { detail?: unknown } | null;
    if (!res.ok) {
      const envelope = data && typeof data === "object" && "error" in data ? data as AgentEnvelope<T> : null;
      const detail = data && typeof data === "object" && "detail" in data ? String(data.detail) : "";
      throw new AgentHttpError(
        res.status,
        envelope?.error?.code || (res.status === 422 ? "invalid_request" : "agent_http_error"),
        envelope?.error?.message || detail || `Agent ${path} -> HTTP ${res.status}`,
        envelope?.error?.retryable ?? res.status >= 500,
        envelope?.steps || [],
      );
    }
    if (!data || typeof data !== "object" || !("ok" in data) || !("result" in data)) {
      throw new AgentHttpError(res.status, "invalid_envelope", "Agent trả về dữ liệu không hợp lệ.", true);
    }
    return data as AgentEnvelope<T>;
  } finally {
    request.close();
  }
}

export const recommender = {
  ready() {
    return call<{ status: string; engine: string; items: number;
      artifacts?: { version?: string; manifest_sha256?: string; catalog_sha256?: string } }>("/ready", undefined, 2000);
  },
  search(query: string, type?: string | null, minPct = DEFAULT_SEARCH_MIN_PCT, clientIp?: string): Promise<SearchResult> {
    return post<SearchResult>("/api/search", { query, type: type || null, min_pct: minPct }, DEFAULT_TIMEOUT, undefined, clientIp);
  },
  chat(message: string, history: { role: string; content: string }[] = [], signal?: AbortSignal, clientIp?: string): Promise<ChatResult> {
    return post<ChatResult>("/api/chat", { message, history }, CHAT_TIMEOUT, signal, clientIp);
  },
  async *chatStream(message: string, history: { role: string; content: string }[], signal: AbortSignal, clientIp?: string) {
    const request = requestDeadline(CHAT_TIMEOUT, signal);
    try {
      const response = await fetch(`${env.recommenderUrl}/api/chat/stream`, {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...forwarded(clientIp) },
        body: JSON.stringify({ message, history }), signal: request.signal,
      });
      if (!response.ok || !response.body || !response.headers.get("content-type")?.includes("text/event-stream")) {
        throw new Error("Invalid chat stream response");
      }
      yield* readChatEvents(response.body);
    } finally {
      request.close();
    }
  },
  personas(signal?: AbortSignal, clientIp?: string): Promise<Persona[]> {
    return call<Persona[]>("/api/personas", undefined, DEFAULT_TIMEOUT, signal, clientIp);
  },
  forYou(persona: number, interested: number[] = [], signal?: AbortSignal, clientIp?: string): Promise<{ recs: RecItem[] }> {
    return post<{ recs: RecItem[] }>("/api/for-you", { persona, interested }, DEFAULT_TIMEOUT, signal, clientIp);
  },
  suggested(): Promise<{ prompts: string[]; welcome: string }> {
    return call<{ prompts: string[]; welcome: string }>("/api/suggested");
  },
  agentPlan<T>(body: unknown, signal?: AbortSignal, clientIp?: string): Promise<AgentEnvelope<T>> {
    return agentPost<T>("/api/agent/plan", body, signal, clientIp);
  },
  agentEvaluate<T>(body: unknown, signal?: AbortSignal, clientIp?: string): Promise<AgentEnvelope<T>> {
    return agentPost<T>("/api/agent/evaluate", body, signal, clientIp);
  },
  agentCoach<T>(body: unknown, signal?: AbortSignal, clientIp?: string): Promise<AgentEnvelope<T>> {
    return agentPost<T>("/api/agent/coach", body, signal, clientIp);
  },
};
