import { render } from "preact";
import { GuestPage } from "./guest";
import { language } from "./i18n";
import "./guest.css";

document.documentElement.lang = language;
const root = document.getElementById("app");
// The address of the page is that of everything that belongs to it.
if (root) render(<GuestPage address={location.pathname.replace(/\/$/, "")} />, root);
