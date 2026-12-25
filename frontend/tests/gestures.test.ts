// Gesture quiz rules: finger counting on real MediaPipe landmarks, and stabilisation.
import { describe, expect, it } from "vitest";

import hands from "./fixtures/hands.json";
import { cameraProblem } from "@/lib/camera";
import { cancel, countFingers, FIST_HOLD_MS, HOLD_MS, MISREAD_MS, raisedFingers, START, stabilize, thumbCounts, toGesture, type Gesture, type Hold } from "@/lib/gestures";

describe("countFingers", () => {
  it.each(hands.map((h) => [h.name, h.expected, h.landmarks] as const))("%s: %i raised", (_, expected, landmarks) => {
    expect(countFingers(landmarks)).toBe(expected);
  });

  it("maps 0 fingers to a fist and no hand to null", () => {
    const fist = hands.find((h) => h.name === "thumbs_up")!.landmarks;
    expect(toGesture(fist)).toBe("fist"); // the thumb is ignored
    expect(toGesture(null)).toBeNull();
    expect(toGesture([])).toBeNull();
  });

  it("says which fingers are raised (drawn on the preview)", () => {
    const victory = hands.find((h) => h.name === "victory")!.landmarks;
    expect(raisedFingers(victory)).toEqual([true, true, false, false]); // index + middle
  });

  it("counts the thumb only in a 3 made with thumb, index and middle finger", () => {
    const counted = hands.filter((h) => thumbCounts(h.landmarks)).map((h) => h.name);
    expect(counted).toEqual(["three_with_thumb"]);
  });
});

describe("cameraProblem", () => {
  const named = (name: string) => Object.assign(new Error(name), { name });

  it("names the usual getUserMedia failures", () => {
    expect(cameraProblem(named("NotAllowedError"), "camera", true)).toBe("denied");
    expect(cameraProblem(named("NotReadableError"), "camera", true)).toBe("busy"); // Teams, Zoom…
    expect(cameraProblem(named("NotFoundError"), "camera", true)).toBe("missing");
  });

  it("blames the page address before anything else, then the model", () => {
    expect(cameraProblem(new TypeError("no mediaDevices"), "camera", false)).toBe("insecure");
    expect(cameraProblem(new Error("fetch failed"), "model", true)).toBe("model");
  });
});

type Reading = [number, Gesture];

// One reading every 50 ms from..to (both included), like a real camera.
function show(value: Gesture, from: number, to: number): Reading[] {
  return Array.from({ length: (to - from) / 50 + 1 }, (_, i) => [from + i * 50, value]);
}

// Feed the readings; return what fired (and when) and the last progress.
function play(readings: Reading[], hold: Hold = START) {
  const fired: Gesture[] = [];
  const times: number[] = [];
  let progress = 0;
  for (const [now, value] of readings) {
    const step = stabilize(hold, value, now);
    hold = step.hold;
    progress = step.progress;
    if (step.fired !== null) {
      fired.push(step.fired);
      times.push(now);
    }
  }
  return { fired, times, progress, hold };
}

describe("stabilize", () => {
  it("answers once the same value is held for 1 s", () => {
    expect(play(show(3, 0, 950)).fired).toEqual([]);
    expect(play(show(3, 0, 950)).progress).toBeCloseTo(0.95);
    expect(play(show(3, 0, HOLD_MS)).fired).toEqual([3]);
  });

  it("needs 1.5 s for a fist (skip)", () => {
    expect(play(show("fist", 0, 1450)).fired).toEqual([]);
    expect(play(show("fist", 0, FIST_HOLD_MS)).fired).toEqual(["fist"]);
  });

  it("a new gesture starts its own countdown when it is first seen", () => {
    const change = [...show(2, 0, 600), ...show(3, 650, 2000)];
    expect(play(change).fired).toEqual([3]);
    expect(play(change).times).toEqual([650 + HOLD_MS]); // nothing lost to the tolerance
  });

  it("a short misread pauses the countdown instead of restarting it", () => {
    // one wrong image out of ten: 1 s of good readings is reached a little later
    const noisy = show(2, 0, 3000).map(([now, value], i): Reading => [now, i % 10 === 9 ? null : value]);
    expect(play(noisy).fired).toEqual([2]);
    expect(play(noisy).times[0]).toBeLessThan(1300);
  });

  it("a misread never answers, and never lets a gesture answer twice", () => {
    expect(play([...show(2, 0, 500), ...show(3, 550, 700), ...show(null, 750, 2000)]).fired).toEqual([]);
    expect(play([...show(4, 0, 1200), ...show(null, 1250, 1300), ...show(4, 1350, 4000)]).fired).toEqual([4]);
  });

  it("does not answer when two values keep alternating", () => {
    const flicker = show(2, 0, 1000).map(([now, value], i): Reading => [now, i % 2 ? 3 : value]);
    expect(play(flicker).fired).toEqual([]);
  });

  it("cancels when the hand leaves the camera", () => {
    expect(play([...show("fist", 0, 1000), ...show(null, 1050, 3000)]).fired).toEqual([]);
    const back = [...show("fist", 0, 1000), ...show(null, 1050, 1050 + MISREAD_MS), ...show("fist", 1350, 2800)];
    expect(play(back).fired).toEqual([]); // 1.45 s since it came back
  });

  it("does not count the time when the tab was hidden", () => {
    expect(play([...show(1, 0, 100), [60_000, 1]]).fired).toEqual([]);
  });

  it("fires once: the gesture must change before firing again", () => {
    expect(play(show(1, 0, 5000)).fired).toEqual([1]);
    expect(play([...show(1, 0, 1000), ...show(4, 1050, 2400)]).fired).toEqual([1, 4]);
  });

  it("Escape cancels the countdown like removing the hand", () => {
    const started = play(show(2, 0, 700)).hold;
    expect(play(show(2, 750, 3000), cancel(started)).fired).toEqual([]);
    expect(play([...show(2, 750, 900), ...show(null, 950, 1300), ...show(2, 1350, 2400)], cancel(started)).fired).toEqual([2]);
  });
});
