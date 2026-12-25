// Gesture quiz: pure rules on the 21 MediaPipe hand landmarks (no camera, no React here).
// Indices from MediaPipe's HandLandmark enum: wrist 0, finger tips 8/12/16/20, middle joints
// (PIP) 6/10/14/18. The thumb (1-4) only counts in the "3" made with thumb, index and
// middle finger; an open hand counts as 4.

export type Point = { x: number; y: number };
export type Gesture = 1 | 2 | 3 | 4 | "fist" | null; // null = no hand

export const WRIST = 0;
export const FINGERS = [
  { tip: 8, pip: 6 }, // index
  { tip: 12, pip: 10 }, // middle
  { tip: 16, pip: 14 }, // ring
  { tip: 20, pip: 18 }, // pinky
];
export const HOLD_MS = 1000; // same value for 1 s to answer
export const FIST_HOLD_MS = 1500; // a fist held 1.5 s skips the question
export const MISREAD_MS = 250; // a shorter change is a misread, not a new gesture
const MAX_GAP_MS = 500; // longest time counted between two readings (the tab was hidden)
export const THUMB = { tip: 4, base: 2 };
const PINKY_BASE = 17;
// Thumb tip / thumb base distance to the pinky's base. Measured on 360 HaGRID photos: at most
// 1.05 when 2 fingers are shown with the thumb folded, at least 1.24 for "3" with the thumb.
const THUMB_OUT = 1.15;

function distance(a: Point, b: Point): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

// A raised finger: its tip is farther from the wrist than its middle joint.
// One boolean per finger: index, middle, ring, pinky (also drawn on the camera preview).
export function raisedFingers(hand: Point[]): boolean[] {
  const wrist = hand[WRIST];
  return FINGERS.map(({ tip, pip }) => distance(hand[tip], wrist) > distance(hand[pip], wrist));
}

// "3" shown with the thumb, the index and the middle finger (usual in French counting).
export function thumbCounts(hand: Point[]): boolean {
  const [index, middle, ring, pinky] = raisedFingers(hand);
  if (!index || !middle || ring || pinky) return false;
  const pinkyBase = hand[PINKY_BASE];
  return distance(hand[THUMB.tip], pinkyBase) > THUMB_OUT * distance(hand[THUMB.base], pinkyBase);
}

export function countFingers(hand: Point[]): number {
  return raisedFingers(hand).filter(Boolean).length + (thumbCounts(hand) ? 1 : 0);
}

export function toGesture(hand: Point[] | null): Gesture {
  if (!hand || hand.length < 21) return null;
  const count = countFingers(hand);
  return count === 0 ? "fist" : (count as 1 | 2 | 3 | 4);
}

// Stabilisation: a gesture fires once it has been seen for its hold time. A short misread
// only pauses the countdown (one blurred image must not restart it). After firing (or
// Escape), the gesture must really change before it can fire again.
export type Hold = {
  value: Gesture;
  held: number; // how long the gesture has been seen, in ms
  seen: number; // time of its last reading
  armed: boolean;
  other: { value: Gesture; since: number } | null; // another reading: a mistake, or a new gesture
};
export const START: Hold = { value: null, held: 0, seen: 0, armed: true, other: null };

export function holdTime(value: Gesture): number {
  return value === "fist" ? FIST_HOLD_MS : HOLD_MS;
}

function read(hold: Hold, value: Gesture, now: number): Hold {
  if (value === hold.value) {
    const seenFor = hold.other ? 0 : Math.min(now - hold.seen, MAX_GAP_MS);
    return { ...hold, held: hold.held + seenFor, seen: now, other: null };
  }
  const other = hold.other?.value === value ? hold.other : { value, since: now };
  if (hold.value !== null && now - hold.seen < MISREAD_MS) return { ...hold, other };
  // Really a new gesture (or no hand): its countdown began when it was first seen.
  return { value, held: now - other.since, seen: now, armed: true, other: null };
}

export function stabilize(previous: Hold, value: Gesture, now: number): { hold: Hold; progress: number; fired: Gesture } {
  const hold = read(previous, value, now);
  if (hold.value === null || !hold.armed) return { hold, progress: 0, fired: null };
  const progress = Math.min(1, hold.held / holdTime(hold.value));
  if (progress < 1) return { hold, progress, fired: null };
  return { hold: { ...hold, armed: false }, progress: 1, fired: hold.value };
}

// Escape: cancel the countdown; the same gesture will not fire until it changes.
export function cancel(hold: Hold): Hold {
  return { ...hold, armed: false };
}
