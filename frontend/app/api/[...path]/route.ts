// The browser only talks to these /api/* routes; they forward to FastAPI (server side).
// Public demo (DEMO_MODE=1): answered here from the demo data, nothing leaves the server,
// except the free questions when the live mode is on (lib/live.ts).
// Accounts: the "session" cookie (HttpOnly JWT) becomes an Authorization header for FastAPI.
import { accountFromToken, bearer, clearSessionCookie, SESSION_COOKIE, sessionCookie } from "@/lib/account";
import { demoReply, isDemo, readCookie, SCORES_COOKIE, STUDY_COOKIE } from "@/lib/demo";
import { isLive, liveReply, needsLive, visitorAddress } from "@/lib/live";

export const maxDuration = 60; // seconds, for a live question while the public API wakes up

const API_URL = process.env.API_URL ?? "http://localhost:8000";
const ALLOWED = [
  /^(health|courses|chat|notions|feynman|quiz|quiz\/result|mastery|plan|review|book\.pdf|uploads)$/,
  /^courses\/[a-z0-9-]+(\/(status|retry))?$/, // status, retry and delete of a course
  /^(auth\/(register|login|logout)|me)$/, // accounts
  /^(study\/(sessions|goal|summary)|study\/sessions\/\d+|trophies)$/, // presence mode
];

type Context = { params: Promise<{ path: string[] }> };

async function forward(request: Request, context: Context): Promise<Response> {
  const { path } = await context.params;
  const target = path.join("/");
  if (!ALLOWED.some((rule) => rule.test(target))) {
    return Response.json({ detail: "Not found" }, { status: 404 });
  }
  if (isDemo()) return demo(request, target);
  if (target === "auth/logout") return new Response(null, { status: 204, headers: { "set-cookie": clearSessionCookie() } });
  const token = readCookie(request.headers.get("cookie"), SESSION_COOKIE);
  const search = new URL(request.url).search;
  const init: RequestInit = { method: request.method, cache: "no-store", headers: bearer(token) };
  if (["POST", "PUT", "PATCH"].includes(request.method)) {
    // JSON for most calls, the raw PDF bytes for /uploads.
    init.body = await request.arrayBuffer();
    init.headers = { ...bearer(token), "content-type": request.headers.get("content-type") ?? "application/json" };
  }
  try {
    const response = await fetch(`${API_URL}/${target}${search}`, init);
    if (target === "auth/login" && response.ok) return signIn(request, await response.json());
    const type = response.headers.get("content-type") ?? "application/json";
    const body = response.status === 204 ? null : response.body;
    return new Response(body, { status: response.status, headers: { "content-type": type } });
  } catch {
    return Response.json({ code: "api", detail: "API unavailable" }, { status: 502 });
  }
}

// Keep the token in the HttpOnly cookie; the page only learns who is signed in.
function signIn(request: Request, body: { token: string }): Response {
  const account = accountFromToken(body.token);
  if (!account) return Response.json({ detail: "Invalid token" }, { status: 502 });
  const secure = new URL(request.url).protocol === "https:";
  const cookie = sessionCookie(body.token, account.expiresAt, secure);
  return Response.json({ email: account.email }, { headers: { "set-cookie": cookie } });
}

async function demo(request: Request, target: string): Promise<Response> {
  const body = request.method === "GET" ? null : await request.json().catch(() => null);
  const header = request.headers.get("cookie");
  const cookies = { scores: readCookie(header, SCORES_COOKIE), study: readCookie(header, STUDY_COOKIE) };
  let reply = demoReply(request.method, target, new URL(request.url).searchParams, body, cookies);
  if (isLive() && needsLive(target, reply)) {
    reply = await liveReply(target, body, visitorAddress(request.headers), cookies.scores);
  }
  const headers = new Headers();
  reply.cookies.forEach((cookie) => headers.append("set-cookie", cookie));
  return Response.json(reply.body, { status: reply.status, headers });
}

export const GET = forward;
export const POST = forward;
export const DELETE = forward;
export const PUT = forward;
export const PATCH = forward;
