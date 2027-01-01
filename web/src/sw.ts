/** The service worker. All decisions are in offline.ts, where tests can reach them. */
import { Offline, kindOf } from "./offline";

interface WorkerEvent extends Event {
  waitUntil(task: Promise<unknown>): void;
}
interface RequestEvent extends WorkerEvent {
  request: Request;
  respondWith(answer: Promise<Response>): void;
}
interface Worker {
  skipWaiting(): Promise<void>;
  clients: { claim(): Promise<void> };
  addEventListener(type: "install" | "activate", listener: (event: WorkerEvent) => void): void;
  addEventListener(type: "fetch", listener: (event: RequestEvent) => void): void;
}

const worker = self as unknown as Worker;
const offline = new Offline(caches, (...request) => fetch(...request));

worker.addEventListener("install", (event) => {
  event.waitUntil(offline.install().then(() => worker.skipWaiting()));
});
worker.addEventListener("activate", (event) => event.waitUntil(worker.clients.claim()));
worker.addEventListener("fetch", (event) => {
  const { request } = event;
  const address = new URL(request.url);
  if (address.origin !== location.origin) return;
  const kind = kindOf(request.method, request.mode, address.pathname);
  if (kind) event.respondWith(offline.answer(kind, request));
});
