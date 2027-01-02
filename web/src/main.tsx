import { render } from "preact";
import { renewAddress } from "./addresses";
import { App } from "./app";
import { language } from "./i18n";
import { loadNames } from "./names";
import "./style.css";

// Only after an installation with a build. While developing, it would hide every change.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  // Without it, everything still works with a connection.
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

document.documentElement.lang = language;
renewAddress();
// Before the pages learn of the change
window.addEventListener("hashchange", renewAddress);

const root = document.getElementById("app");
if (root) void loadNames().then(() => render(<App />, root));
