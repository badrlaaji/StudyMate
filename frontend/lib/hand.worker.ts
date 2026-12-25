// Hand detection in a Web Worker: each image takes tens of milliseconds of computing, which
// froze the page when it ran there. The images stay in this browser.
import { FilesetResolver, HandLandmarker } from "@mediapipe/tasks-vision";

// The WASM runtime is served by our site (scripts/copy-mediapipe.mjs); the model comes from
// Google's official, versioned URL.
const WASM_PATH = "/mediapipe";
const MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task";

async function load(): Promise<HandLandmarker> {
  const vision = await FilesetResolver.forVisionTasks(WASM_PATH);
  const landmarker = await HandLandmarker.createFromOptions(vision, {
    baseOptions: { modelAssetPath: MODEL_URL },
    runningMode: "VIDEO",
    numHands: 1,
  });
  self.postMessage({ connections: HandLandmarker.HAND_CONNECTIONS });
  return landmarker;
}

function report(error: unknown) {
  self.postMessage({ error: String(error) });
}

const loading = load();
loading.catch(report);

self.onmessage = async (event: MessageEvent<{ frame: ImageBitmap; now: number }>) => {
  const { frame, now } = event.data;
  try {
    const landmarker = await loading;
    self.postMessage({ hand: landmarker.detectForVideo(frame, now).landmarks[0] ?? null });
  } catch (error) {
    report(error);
  } finally {
    frame.close();
  }
};
