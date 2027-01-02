import { useEffect, useState } from "preact/hooks";
import { type Box, type Info, type Photo, api } from "./api";

/** Nobody looks for names while skipping through photos. */
const DELAY = 200;
/** Below this line, in percent of the height, a name goes above its face. */
export const LOW = 88;

/** The people in the open photo. Loads only while `wanted`, and again after that changes. */
export function useFaces(photo: Photo | undefined, wanted: boolean): Info["faces"] {
  const [found, setFound] = useState<{ id: string; faces: Info["faces"] } | null>(null);
  const id = photo?.[0];
  useEffect(() => {
    if (!photo || !wanted) return;
    let current = true;
    const timer = setTimeout(() => {
      api.info(photo).then(
        ({ faces }) => current && setFound({ id: photo[0], faces }),
        // The photo is what counts. Without names it looks as always.
        () => {},
      );
    }, DELAY);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [id, wanted]);
  return found && found.id === id ? found.faces : [];
}

/** Shows a name while the mouse is over a face. The details have the names for everybody else. */
export function FaceNames({ faces, rotation }: { faces: Info["faces"]; rotation: number }) {
  return (
    <>
      {faces.map(({ id, name, box }) => {
        if (!name) return null;
        const [left, top, width, height] = turnBox(box, rotation);
        return (
          <div
            key={id}
            class={top + height > LOW ? "face-name above" : "face-name"}
            aria-hidden
            style={{ left: `${left}%`, top: `${top}%`, width: `${width}%`, height: `${height}%` }}
          >
            <span>{name}</span>
          </div>
        );
      })}
    </>
  );
}

/** Where a box is after the photo was turned to the right by 0, 90, 180 or 270 degrees */
export function turnBox([left, top, width, height]: Box, rotation: number): Box {
  const right = 100 - left - width;
  const bottom = 100 - top - height;
  if (rotation === 90) return [bottom, left, height, width];
  if (rotation === 180) return [right, bottom, width, height];
  if (rotation === 270) return [top, right, height, width];
  return [left, top, width, height];
}
