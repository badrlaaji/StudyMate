// The page's side of the hand detection worker: one image out, 21 points back.
import type { Point } from "@/lib/gestures";

export type Connection = { start: number; end: number };
type Reply = { connections: Connection[]; hand: Point[] | null; error?: string };

export type HandTracker = {
  ready: Promise<Connection[]>; // the model is loaded; gives the links to draw between points
  detect: (video: HTMLVideoElement, now: number) => Promise<Point[] | null>; // one at a time
  close: () => void;
};

export function createHandTracker(): HandTracker {
  const worker = new Worker(new URL("./hand.worker.ts", import.meta.url), { type: "module" });

  function nextReply(): Promise<Reply> {
    return new Promise((resolve, reject) => {
      worker.onmessage = ({ data }: MessageEvent<Reply>) => (data.error ? reject(new Error(data.error)) : resolve(data));
      worker.onerror = (event) => reject(new Error(event.message));
    });
  }

  const ready = nextReply().then((reply) => reply.connections);
  ready.catch(() => {}); // the caller reads it later, after the camera's own errors

  return {
    ready,
    async detect(video, now) {
      const frame = await createImageBitmap(video);
      const reply = nextReply();
      worker.postMessage({ frame, now }, [frame]); // moved to the worker, not copied
      return (await reply).hand;
    },
    close: () => worker.terminate(),
  };
}
