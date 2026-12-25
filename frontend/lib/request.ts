// Calls from the pages to this site's /api/* routes: the data, or why it failed.
import { DICTS, type Dict } from "@/lib/i18n";

// The codes of errors.py and api/main.py, plus "api" when FastAPI itself does not answer.
export type Problem = keyof Dict["problems"]["texts"];
export type Reply<T> = { ok: true; data: T } | { ok: false; status: number; problem: Problem; detail: string };

export function toProblem(code: unknown): Problem {
  return typeof code === "string" && Object.hasOwn(DICTS.en.problems.texts, code) ? (code as Problem) : "unknown";
}

export async function request<T>(path: string, init?: RequestInit): Promise<Reply<T>> {
  try {
    const response = await fetch(path, init);
    const body = await response.json().catch(() => null); // 204 (deleted) has no body
    if (response.ok && (body !== null || response.status === 204)) return { ok: true, data: body as T };
    const detail = typeof body?.detail === "string" ? body.detail : "";
    return { ok: false, status: response.status, problem: toProblem(body?.code), detail };
  } catch {
    return { ok: false, status: 0, problem: "api", detail: "" }; // the site itself is stopped
  }
}

export function postJson<T>(path: string, body: object): Promise<Reply<T>> {
  return request<T>(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Daily limits of the public demo: trying again before tomorrow changes nothing.
export function canRetry(problem: Problem): boolean {
  return problem !== "visitor_limit" && problem !== "daily_limit";
}

// The command that fixes or explains a problem, to copy into a terminal.
export function fixCommand(problem: Problem, course: string): string | null {
  if (problem === "api") return ".\\scripts\\dev.ps1";
  if (problem === "not_indexed") return `uv run python -m course.add ${course}`;
  if (problem === "database") return "uv run python -m scripts.check_env db";
  if (problem === "llm_key") return "uv run python -m scripts.check_env gemini";
  return null;
}
