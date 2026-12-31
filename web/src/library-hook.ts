import { useEffect, useState } from "preact/hooks";
import { Library, type Source } from "./library";

/** A library that lives as long as the component and redraws it when something was loaded. */
export function useLibrary(
  run: string | undefined,
  source: Source,
  onOutdated: () => Promise<void>,
  onError: (error: unknown) => void,
): Library | null {
  const [library, setLibrary] = useState<Library | null>(null);
  const [, redraw] = useState(0);
  useEffect(() => {
    if (run === undefined) return;
    const created = new Library(run, source, {
      changed: () => redraw((count) => count + 1),
      outdated: () => void onOutdated(),
      failed: onError,
    });
    setLibrary(created);
    return () => created.close();
  }, [run, source, onOutdated, onError]);
  return library;
}
