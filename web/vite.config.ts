import { defineConfig } from "vite";

// Vite compiles JSX for Preact on its own, following "jsxImportSource" in tsconfig.json.
export default defineConfig({
  // Safari 17 is the first version that shows HEIC, so nothing older is supported.
  // Inlined files would need exceptions in the Content-Security-Policy.
  build: {
    target: "safari17",
    assetsInlineLimit: 0,
    rolldownOptions: {
      input: { index: "index.html", sw: "src/sw.ts" },
      output: {
        // Browsers look for the service worker at the same address after an update.
        entryFileNames: ({ name }) => (name === "sw" ? "sw.js" : "assets/[name]-[hash].js"),
      },
    },
  },
  server: { proxy: { "/api": "http://127.0.0.1:8420" } },
});
