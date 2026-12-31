import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "./api";
import { PACK_SIZE, unpack } from "./library";

const DELAY = 150;

/** Tiles of any photos, one pack after the other. They stay until the page closes. */
export function useTiles(run: string | undefined, wanted: string[]): Map<string, string> {
  const [tiles, setTiles] = useState(new Map<string, string>());
  const known = useRef(new Map<string, string>());
  const missing = wanted.filter((id) => !known.current.has(id)).slice(0, PACK_SIZE);
  const key = missing.join(",");
  useEffect(() => {
    if (!run || !key) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      const ids = key.split(",");
      try {
        const pack = unpack(await api.tiles(run, ids, controller.signal));
        if (controller.signal.aborted) return;
        ids.forEach((id, index) => {
          const tile = pack[index];
          known.current.set(id, tile ? URL.createObjectURL(tile) : "");
        });
        setTiles(new Map(known.current));
      } catch {
        // Everything also works without pictures.
      }
    }, DELAY);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [run, key]);
  useEffect(
    () => () => {
      for (const url of known.current.values()) if (url) URL.revokeObjectURL(url);
    },
    [],
  );
  return tiles;
}
