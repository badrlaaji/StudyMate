// Live questions of the public demo: only what the prepared answers do not cover leaves the server.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { POST } from "@/app/api/[...path]/route";
import { findCourse, readCookie, readScores, SCORES_COOKIE } from "@/lib/demo";
import { isLive, visitorAddress } from "@/lib/live";
import { canRetry, toProblem } from "@/lib/request";

const course = findCourse("data-science")!;
const FREE = "Why do neural networks need activation functions?";
let calls: { url: string; init: RequestInit }[] = [];

function answerWith(status: number, body: unknown) {
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return Response.json(body, { status });
  });
}

function post(path: string, body: object) {
  const headers = { "content-type": "application/json", "x-real-ip": "203.0.113.7" };
  const request = new Request(`https://demo.test/api/${path}`, { method: "POST", headers, body: JSON.stringify(body) });
  return POST(request, { params: Promise.resolve({ path: path.split("/") }) });
}

beforeEach(() => {
  calls = [];
  vi.stubEnv("DEMO_MODE", "1");
  vi.stubEnv("LIVE_API_URL", "https://api.test");
  vi.stubEnv("PUBLIC_API_SECRET", "shared");
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("live mode", () => {
  it("needs the demo mode, an address and a secret", () => {
    expect(isLive()).toBe(true);
    vi.stubEnv("PUBLIC_API_SECRET", "");
    expect(isLive()).toBe(false);
    vi.stubEnv("PUBLIC_API_SECRET", "shared");
    vi.stubEnv("DEMO_MODE", "");
    expect(isLive()).toBe(false);
  });

  it("sends a free question with the secret and the visitor's address", async () => {
    answerWith(200, { route: "answer", lang: "en", status: "ok", answer: "Because.", citations: [{ page: 1, excerpt: "x" }] });
    const reply = await (await post("chat", { message: FREE, lang: "en" })).json();
    expect(reply.answer).toBe("Because.");
    expect(calls[0].url).toBe("https://api.test/chat");
    expect(calls[0].init.headers).toMatchObject({ "x-api-secret": "shared", "x-visitor": "203.0.113.7" });
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ message: FREE, lang: "en", course: "data-science" });
  });

  it("keeps the prepared answers, the quiz and the plan free of any call", async () => {
    answerWith(500, {});
    for (const message of [course.answers[0].question, "Quiz me", "Que dois-je réviser ?"]) {
      expect((await post("chat", { message })).status).toBe(200);
    }
    expect((await post("quiz", { n: 3, lang: "en" })).status).toBe(200);
    expect(calls).toEqual([]);
  });

  it("answers a quiz request found by the model from the prepared data", async () => {
    answerWith(200, { route: "quiz", lang: "fr", status: "no_notions", answer: null, citations: [] });
    const reply = await (await post("chat", { message: "Donne-moi des exercices", lang: "fr" })).json();
    expect([reply.route, reply.status, reply.quiz.length]).toEqual(["quiz", "ok", 3]);
  });

  it("saves the score of a free explanation in the cookie", async () => {
    const notion = course.notions[0].id;
    answerWith(200, { score: 4, covered: [], missing: [], errors: [], follow_up: "?", pages: [1], recorded: false });
    const response = await post("feynman", { notion_id: notion, explanation: "A free explanation, long enough.", lang: "en" });
    expect((await response.json()).recorded).toBe(true);
    const cookie = (response.headers.get("set-cookie") ?? "").split(";")[0];
    expect(readScores(readCookie(cookie, SCORES_COOKIE))).toEqual({ "data-science": { [notion]: [4] } });
  });

  it("says which limit is reached, and hides every other failure behind one message", async () => {
    const codes = [];
    for (const code of ["visitor_limit", "daily_limit", "quota", "llm_key", "database"]) {
      answerWith(503, { code, detail: "internal detail" });
      const response = await post("chat", { message: FREE });
      const body = await response.json();
      expect(JSON.stringify(body)).not.toContain("internal detail");
      codes.push(body.code);
    }
    expect(codes).toEqual(["visitor_limit", "daily_limit", "live_down", "live_down", "live_down"]);
    expect(codes.map(toProblem)).toEqual(codes); // each one has its text
    expect([canRetry("visitor_limit"), canRetry("live_down")]).toEqual([false, true]);
  });

  it("survives an API that does not answer", async () => {
    vi.stubGlobal("fetch", async () => {
      throw new Error("no network");
    });
    expect((await (await post("chat", { message: FREE })).json()).code).toBe("live_down");
  });

  it("reads the address set by the host", () => {
    expect(visitorAddress(new Headers({ "x-forwarded-for": "203.0.113.7, 10.0.0.1" }))).toBe("203.0.113.7");
    expect(visitorAddress(new Headers())).toBe("");
  });
});
