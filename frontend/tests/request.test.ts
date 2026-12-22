// Why a call failed: codes of the API, and what the page advises.
import { afterEach, describe, expect, it, vi } from "vitest";

import { DICTS } from "@/lib/i18n";
import { fixCommand, postJson, request, toProblem, type Problem } from "@/lib/request";

afterEach(() => vi.unstubAllGlobals());

function answer(status: number, body: object | null) {
  vi.stubGlobal("fetch", async () => new Response(body && JSON.stringify(body), { status }));
}

describe("request", () => {
  it("returns the data", async () => {
    answer(200, { questions: [] });
    expect(await postJson("/api/quiz", {})).toEqual({ ok: true, data: { questions: [] } });
  });

  it("accepts an empty 204 (course deleted)", async () => {
    answer(204, null);
    expect((await request("/api/courses/x", { method: "DELETE" })).ok).toBe(true);
  });

  it("names the problem from the API's code", async () => {
    answer(503, { code: "llm_key", detail: "no key" });
    expect(await postJson("/api/chat", {})).toEqual({ ok: false, status: 503, problem: "llm_key", detail: "no key" });
  });

  it("survives an error page that is not JSON, and a stopped server", async () => {
    vi.stubGlobal("fetch", async () => new Response("<html>", { status: 500 }));
    expect(await request("/api/chat")).toMatchObject({ ok: false, problem: "unknown" });
    vi.stubGlobal("fetch", async () => Promise.reject(new TypeError("Failed to fetch")));
    expect(await request("/api/chat")).toMatchObject({ ok: false, status: 0, problem: "api" });
  });
});

describe("problems", () => {
  it("only trusts known codes", () => {
    expect(toProblem("quota")).toBe("quota");
    expect([undefined, 42, "constructor"].map(toProblem)).toEqual(["unknown", "unknown", "unknown"]);
  });

  it("gives a command with every text that ends with a colon, in both languages", () => {
    for (const t of [DICTS.en, DICTS.fr]) {
      for (const [problem, text] of Object.entries(t.problems.texts)) {
        expect(fixCommand(problem as Problem, "statistics") !== null, problem).toBe(text.endsWith(":"));
      }
    }
    expect(fixCommand("not_indexed", "statistics")).toBe("uv run python -m course.add statistics");
  });
});
