// The conversation kept in the browser tab.
import { describe, expect, it } from "vitest";

import { forgetThread, readThread, saveThread, tabStore, type Message } from "@/lib/thread";

function fakeStore() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
}
const question = (text: string): Message => ({ role: "user", text });
const answer = (text: string): Message => ({ role: "assistant", text });

describe("thread", () => {
  it("is kept per course and can be erased", () => {
    const store = fakeStore();
    saveThread("statistics", [question("q"), answer("a")], store);
    expect(readThread("statistics", store)).toEqual([question("q"), answer("a")]);
    expect(readThread("data-science", store)).toEqual([]);
    forgetThread("statistics", store);
    expect(readThread("statistics", store)).toEqual([]);
  });

  it("drops a failed question with its error, and old messages", () => {
    const store = fakeStore();
    const failure: Message = { role: "assistant", text: "", problem: "quota" };
    saveThread("c", [question("ok"), answer("yes"), question("lost"), failure], store);
    expect(readThread("c", store)).toEqual([question("ok"), answer("yes")]);
    saveThread("c", Array.from({ length: 50 }, (_, i) => answer(String(i))), store);
    expect(readThread("c", store)).toHaveLength(40);
  });

  it("starts again when the storage is blocked or damaged", () => {
    const blocked = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("full"); }, removeItem: () => {} };
    expect(readThread("c", blocked)).toEqual([]);
    expect(() => saveThread("c", [answer("a")], blocked)).not.toThrow();
    expect(readThread("c", { ...blocked, getItem: () => "{not json" })).toEqual([]);
    expect(readThread("c", tabStore())).toEqual([]); // no window here: same as a blocked storage
  });
});
