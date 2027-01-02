import { defineConfig } from "vite";

// The page for guests, see src/guest.tsx. It is built on its own, because guests only reach
// addresses below /s/ and get nothing of the app.
export default defineConfig({
  base: "/s/",
  publicDir: false,
  build: {
    target: "safari17",
    assetsInlineLimit: 0,
    outDir: "dist/share",
    rolldownOptions: { input: { share: "share.html" } },
  },
  server: { proxy: { "^/s/[A-Za-z0-9_-]{32}/": "http://127.0.0.1:8421" } },
});
