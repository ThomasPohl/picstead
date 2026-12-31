import { useEffect, useRef } from "preact/hooks";

/** The back gesture of the device closes a full-screen view. The page below is locked meanwhile. */
export function useBackToClose(isOpen: boolean, close: () => void) {
  const latest = useRef(close);
  latest.current = close;
  useEffect(() => {
    if (!isOpen) return;
    history.pushState({ viewer: true }, "");
    let gone = false;
    const back = () => {
      gone = true;
      latest.current();
    };
    window.addEventListener("popstate", back);
    const app = document.getElementById("app");
    if (app) app.inert = true;
    return () => {
      window.removeEventListener("popstate", back);
      if (app) app.inert = false;
      if (!gone) history.back();
    };
  }, [isOpen]);
}
