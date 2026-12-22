// Keyboard of the quiz: 1 to 4 answer, P skips, Enter goes on.
export type QuizKey = { kind: "answer"; option: number } | { kind: "skip" } | { kind: "next" };
type Key = Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "repeat">;

export function quizKey(event: Key): QuizKey | null {
  // Ctrl+P prints and Ctrl+1 changes tab: browser shortcuts are not answers.
  if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return null;
  if (/^[1-4]$/.test(event.key)) return { kind: "answer", option: Number(event.key) - 1 };
  if (event.key.toLowerCase() === "p") return { kind: "skip" };
  return event.key === "Enter" ? { kind: "next" } : null;
}
