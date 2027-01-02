/** The service worker. All decisions are in offline.ts, where tests can reach them. */
import { Offline, kindOf } from "./offline";
import { messageOf } from "./push-text";

interface WorkerEvent extends Event {
  waitUntil(task: Promise<unknown>): void;
}
interface RequestEvent extends WorkerEvent {
  request: Request;
  respondWith(answer: Promise<Response>): void;
}
interface PushEvent extends WorkerEvent {
  data: { text(): string } | null;
}
interface ClickEvent extends WorkerEvent {
  notification: { data: unknown; close(): void };
}
interface Page {
  focus(): Promise<Page>;
  navigate(address: string): Promise<Page | null>;
}
interface Worker {
  skipWaiting(): Promise<void>;
  registration: { showNotification(title: string, options: object): Promise<void> };
  clients: {
    claim(): Promise<void>;
    matchAll(filter: { type: "window" }): Promise<Page[]>;
    openWindow(address: string): Promise<Page | null>;
  };
  addEventListener(type: "push", listener: (event: PushEvent) => void): void;
  addEventListener(type: "notificationclick", listener: (event: ClickEvent) => void): void;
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
worker.addEventListener("push", (event) => {
  const { body, page } = messageOf(event.data?.text() ?? "");
  // A later one about the same replaces this one.
  const options = { body, icon: "/apple-touch-icon.png", tag: body, data: `/${page}` };
  event.waitUntil(worker.registration.showNotification("Picstead", options));
});
worker.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(open(String(event.notification.data)));
});

async function open(address: string): Promise<void> {
  const [page] = await worker.clients.matchAll({ type: "window" });
  if (!page) return void (await worker.clients.openWindow(address));
  await page.focus();
  await page.navigate(address);
}
