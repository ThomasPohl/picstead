import { type ComponentChildren, createContext } from "preact";
import { createPortal } from "preact/compat";
import { useContext, useEffect, useState } from "preact/hooks";
import { t } from "./i18n";

const DURATION = 10_000;

interface Notice {
  text: string;
  undo?: (() => void) | undefined;
}

const NotifyContext = createContext<(notice: Notice) => void>(() => {});

/** Shows a short message at the bottom of any page. It stays when the page changes. */
export function useNotify(): (notice: Notice) => void {
  return useContext(NotifyContext);
}

export function Notices({ children }: { children: ComponentChildren }) {
  const [notice, setNotice] = useState<Notice | null>(null);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), DURATION);
    return () => clearTimeout(timer);
  }, [notice]);
  return (
    <NotifyContext.Provider value={setNotice}>
      {children}
      {/* Outside of the app, which cannot be used while a photo is open */}
      {createPortal(
        <div role="status">
          {notice && (
            <p class="message toast">
              {notice.text}
              {notice.undo && (
                <button
                  type="button"
                  onClick={() => {
                    setNotice(null);
                    notice.undo?.();
                  }}
                >
                  {t("Undo")}
                </button>
              )}
            </p>
          )}
        </div>,
        document.body,
      )}
    </NotifyContext.Provider>
  );
}
