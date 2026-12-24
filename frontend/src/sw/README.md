# Service Worker & Web Push

PWA precaching and installability are currently configured via `vite-plugin-pwa` in `frontend/vite.config.ts`.
On branch `feat/notifications-adapters`, switch to `strategies: 'injectManifest'` with a custom worker here to handle Web Push `push` and `notificationclick` events for urgent blood requests.
