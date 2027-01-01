import { type ComponentChildren, createContext } from "preact";
import { createPortal } from "preact/compat";
import { useContext, useLayoutEffect, useMemo, useState } from "preact/hooks";
import type { Photo } from "./api";
import { type Collected, type Place, placeKey, toggled, toolsFor } from "./collecting";
import { SelectionBar } from "./selection";

interface Collecting {
  /** null while nothing is being selected */
  collected: Collected | null;
  toggle: (photos: Photo[], from: string) => void;
  start: () => void;
  stop: () => void;
  setPlace: (place: Place) => void;
}

const CollectingContext = createContext<Collecting>({
  collected: null,
  toggle: () => {},
  start: () => {},
  stop: () => {},
  setPlace: () => {},
});

const NOWHERE: Place = {};

interface Props {
  /** The index from which tiles can be loaded */
  run: string | undefined;
  /** Photos have changed in a way that changes which ones a page shows. */
  onChanged: () => void;
  children: ComponentChildren;
}

/** Keeps the selection while people go from page to page, so that they can collect photos. */
export function CollectingProvider({ run, onChanged, children }: Props) {
  const [collected, setCollected] = useState<Collected | null>(null);
  const [place, setPlace] = useState<Place>(NOWHERE);
  const value = useMemo(
    () => ({
      collected,
      toggle: (photos: Photo[], from: string) => setCollected((old) => toggled(old, photos, from)),
      start: () => setCollected(new Map()),
      stop: () => setCollected(null),
      setPlace,
    }),
    [collected],
  );
  return (
    <CollectingContext.Provider value={value}>
      {children}
      {collected &&
        // Without any photos, other pages have no use for it.
        (collected.size > 0 || place !== NOWHERE) &&
        createPortal(
          <SelectionBar
            run={run}
            photos={[...collected.values()].map(({ photo }) => photo)}
            {...toolsFor(collected, place)}
            onRemove={(photo) => value.toggle([photo], "")}
            onDone={value.stop}
            onChanged={onChanged}
          />,
          document.body,
        )}
    </CollectingContext.Provider>
  );
}

/** For a page with photos. Selecting there continues what was selected elsewhere. */
export function useCollecting({ album, tag, person }: Place) {
  const { collected, toggle, start, stop, setPlace } = useContext(CollectingContext);
  useLayoutEffect(() => {
    setPlace({ album, tag, person });
    return () => setPlace(NOWHERE);
  }, [album, tag, person, setPlace]);
  const from = placeKey({ album, tag, person });
  return { collected, toggle: (photos: Photo[]) => toggle(photos, from), start, stop };
}
