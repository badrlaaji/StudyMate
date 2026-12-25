// Live questions of the public demo: what the prepared answers do not cover goes to the
// public API (api/public.py), which asks an open model within strict daily limits.
// Off unless LIVE_API_URL and PUBLIC_API_SECRET are set: the demo then calls nothing.
import {
  addScore,
  findCourse,
  isDemo,
  quizOrPlan,
  readScores,
  scoresCookie,
  toLang,
  type DemoReply,
} from "@/lib/demo";

const TIMEOUT_MS = 55_000; // just under the time limit of the route
const LIMITS = ["visitor_limit", "daily_limit"];

export function isLive(): boolean {
  return isDemo() && Boolean(process.env.LIVE_API_URL && process.env.PUBLIC_API_SECRET);
}

// True when the prepared data has no answer to this question or explanation.
export function needsLive(path: string, reply: DemoReply): boolean {
  const body = reply.body as { status?: string; detail?: string };
  return (path === "chat" && body.status === "demo_only") || (path === "feynman" && body.detail === "demo_only");
}

// The visitor's address, set by the host (Vercel); the public API only stores a hash of it.
export function visitorAddress(headers: Headers): string {
  return headers.get("x-real-ip") ?? headers.get("x-forwarded-for")?.split(",")[0].trim() ?? "";
}

function failure(code: unknown): DemoReply {
  const known = LIMITS.includes(String(code)) ? String(code) : "live_down";
  return { status: 503, body: { code: known, detail: "No live answer" }, cookies: [] };
}

// Ask the public API; scores stay in the visitor's cookie, like the rest of the demo.
export async function liveReply(path: string, body: any, visitor: string, scoresValue?: string): Promise<DemoReply> {
  const course = findCourse(body.course)!; // the demo reply already checked it
  const lang = toLang(body.lang);
  const asked = path === "chat" ? { message: body.message } : { notion_id: body.notion_id, explanation: body.explanation };
  try {
    const response = await fetch(`${process.env.LIVE_API_URL}/${path}`, {
      method: "POST",
      cache: "no-store",
      headers: {
        "content-type": "application/json",
        "x-api-secret": process.env.PUBLIC_API_SECRET ?? "",
        "x-visitor": visitor,
      },
      body: JSON.stringify({ ...asked, lang, course: course.id }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const data = await response.json();
    if (!response.ok) return failure(data.code);
    const scores = readScores(scoresValue);
    if (path === "chat") {
      const prepared = quizOrPlan(data.route, scores, course, toLang(data.lang));
      return { status: 200, body: prepared ?? data, cookies: [] };
    }
    const saved = addScore(scores, course.id, body.notion_id, data.score);
    return { status: 200, body: { ...data, recorded: true }, cookies: [scoresCookie(saved)] };
  } catch {
    return failure(null); // API asleep, unreachable or too slow
  }
}
