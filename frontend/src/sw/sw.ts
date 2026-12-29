/// <reference lib="ES2022" />
import {
  cleanupOutdatedCaches,
  createHandlerBoundToURL,
  precacheAndRoute,
} from 'workbox-precaching';
import { NavigationRoute, registerRoute } from 'workbox-routing';

interface PrecacheEntry {
  url: string;
  revision?: string | null;
}

interface SwNotificationData {
  url?: string;
  type?: string;
  alert_id?: string;
  request_id?: string;
}

interface SwPushPayload {
  title?: string;
  body?: string;
  tag?: string;
  data?: SwNotificationData;
}

interface SwWindowClient {
  url: string;
  focus(): Promise<SwWindowClient>;
}

interface SwClients {
  matchAll(options?: { type?: string; includeUncontrolled?: boolean }): Promise<SwWindowClient[]>;
  openWindow(url: string): Promise<SwWindowClient | null>;
}

interface SwPushEvent extends Event {
  data?: { json(): SwPushPayload; text(): string } | null;
  waitUntil(promise: Promise<unknown>): void;
}

interface SwNotificationClickEvent extends Event {
  notification: {
    data?: SwNotificationData;
    close(): void;
  };
  waitUntil(promise: Promise<unknown>): void;
}

interface SwMessageEvent extends Event {
  data?: { type?: string } | null;
}

interface SwRegistration {
  showNotification(
    title: string,
    options?: {
      body?: string;
      tag?: string;
      icon?: string;
      badge?: string;
      data?: SwNotificationData;
    },
  ): Promise<void>;
}

interface SwGlobalScope {
  __WB_MANIFEST: Array<PrecacheEntry | string>;
  registration: SwRegistration;
  clients: SwClients;
  location: Location;
  skipWaiting(): Promise<void>;
  addEventListener(type: 'push', listener: (event: SwPushEvent) => void): void;
  addEventListener(
    type: 'notificationclick',
    listener: (event: SwNotificationClickEvent) => void,
  ): void;
  addEventListener(type: 'message', listener: (event: SwMessageEvent) => void): void;
}

declare global {
  interface Window {
    __WB_MANIFEST: Array<PrecacheEntry | string>;
  }
}

const sw = self as unknown as SwGlobalScope;

cleanupOutdatedCaches();
precacheAndRoute(self.__WB_MANIFEST);

// SPA navigation fallback excluding API and health routes (matching nginx.conf).
const navigationHandler = createHandlerBoundToURL('/index.html');
registerRoute(
  new NavigationRoute(navigationHandler, {
    denylist: [/^\/api\//, /^\/health\//],
  }),
);

sw.addEventListener('message', (event) => {
  if (event.data?.type === 'SKIP_WAITING') {
    void sw.skipWaiting();
  }
});

sw.addEventListener('push', (event) => {
  let payload: SwPushPayload = {};
  if (event.data) {
    try {
      payload = event.data.json();
    } catch {
      payload = { body: event.data.text() };
    }
  }

  const title = payload.title ?? 'Metsié-Maya';
  const options = {
    body: payload.body ?? '',
    tag: payload.tag ?? 'mm-alert',
    icon: '/favicon.svg',
    badge: '/favicon.svg',
    data: payload.data ?? { url: '/donor/alerts' },
  };

  event.waitUntil(sw.registration.showNotification(title, options));
});

sw.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const targetUrl = event.notification.data?.url ?? '/donor/alerts';

  event.waitUntil(
    (async () => {
      const clientList = await sw.clients.matchAll({
        type: 'window',
        includeUncontrolled: true,
      });
      const resolved = new URL(targetUrl, sw.location.origin).href;
      for (const client of clientList) {
        if (client.url === resolved || client.url.startsWith(sw.location.origin)) {
          await client.focus();
          return;
        }
      }
      await sw.clients.openWindow(resolved);
    })(),
  );
});
