import { render } from "preact";
import { App } from "./app";
import "./style.css";

// Only after an installation with a build. While developing, it would hide every change.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  // Without it, everything still works with a connection.
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

const root = document.getElementById("app");
if (root) render(<App />, root);
