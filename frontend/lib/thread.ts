// The conversation of a course, kept in this browser tab only (sessionStorage):
// opening the quiz and coming back does not lose it, closing the tab erases it.
import type { PlanRow } from "@/lib/api";
import type { Problem } from "@/lib/request";

export type Citation = { page: number; excerpt: string };
export type ChatReply = {
  route: string;
  answer: string | null;
  citations: Citation[];
  status: string;
  plan?: Pick<PlanRow, "notion_id" | "name" | "score" | "pages">[] | null;
};
export type Message = { role: "user" | "assistant"; text: string; reply?: ChatReply; problem?: Problem };
type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

const NO_STORE: Store = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const PREFIX = "studymate:thread:";
const MAX_MESSAGES = 40;

// A browser that blocks storage throws as soon as sessionStorage is read.
export function tabStore(): Store {
  try {
    return window.sessionStorage;
  } catch {
    return NO_STORE;
  }
}

// A failed question is not kept: after a reload, only real answers remain.
export function withoutFailures(messages: Message[]): Message[] {
  return messages.filter((message, i) => !message.problem && !messages[i + 1]?.problem);
}

export function readThread(course: string, store: Store): Message[] {
  try {
    const saved: unknown = JSON.parse(store.getItem(PREFIX + course) ?? "[]");
    return Array.isArray(saved) ? saved : [];
  } catch {
    return []; // storage blocked or damaged: start a new conversation
  }
}

export function saveThread(course: string, messages: Message[], store: Store): void {
  try {
    store.setItem(PREFIX + course, JSON.stringify(withoutFailures(messages).slice(-MAX_MESSAGES)));
  } catch {
    // storage full or blocked: the conversation still works, it is just not kept
  }
}

export function forgetAllThreads(): void {
  try {
    const store = window.sessionStorage;
    Object.keys(store).filter((key) => key.startsWith(PREFIX)).forEach((key) => store.removeItem(key));
  } catch {
    // storage blocked: nothing was kept
  }
}

export function forgetThread(course: string, store: Store): void {
  try {
    store.removeItem(PREFIX + course);
  } catch {
    // nothing was stored
  }
}
