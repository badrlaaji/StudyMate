// Quiz keyboard: answers, skip, next, and the browser shortcuts it must leave alone.
import { describe, expect, it } from "vitest";

import { quizKey } from "@/lib/quizKeys";

const press = (key: string, more = {}) => quizKey({ key, ctrlKey: false, metaKey: false, altKey: false, repeat: false, ...more });

describe("quizKey", () => {
  it("reads 1 to 4, P and Enter", () => {
    expect(press("1")).toEqual({ kind: "answer", option: 0 });
    expect(press("4")).toEqual({ kind: "answer", option: 3 });
    expect([press("p"), press("P")]).toEqual([{ kind: "skip" }, { kind: "skip" }]);
    expect(press("Enter")).toEqual({ kind: "next" });
  });

  it("ignores the other keys, a held key and browser shortcuts", () => {
    expect(["0", "5", " ", "Escape", "F1"].map((key) => press(key))).toEqual([null, null, null, null, null]);
    expect(press("Enter", { repeat: true })).toBeNull();
    expect(press("p", { ctrlKey: true })).toBeNull(); // print
    expect(press("1", { metaKey: true })).toBeNull(); // first tab
  });
});
