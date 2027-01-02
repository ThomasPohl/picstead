/**
 * The expert mode: numbers behind what the nightly run has recognized. Every kind of data is
 * one key in the answer of the service and one part here.
 */
import { useEffect, useState } from "preact/hooks";
import { type Photo, type RawData, type RawFace, type RawGroup, api } from "./api";
import { LOW, turnBox } from "./face-names";
import { isExpert, setExpert } from "./expert";
import { count } from "./format";
import { LOCALE, t } from "./i18n";
import { FaceTile } from "./people-page";

/** Nobody reads numbers while skipping through photos. */
const DELAY = 200;

const decimal = (value: number, digits = 2) =>
  value.toLocaleString(LOCALE, { minimumFractionDigits: digits, maximumFractionDigits: digits });

const ORIGINS = {
  face: t("By hand, for this face"),
  group: t("By hand, for the whole group"),
  learned: t("Learned from a correction"),
};

/** Applies to this device, like the language */
export function ExpertChoice() {
  const [on, setOn] = useState(isExpert);
  return (
    <label class="check">
      <input
        type="checkbox"
        checked={on}
        onChange={({ currentTarget }) => {
          if (setExpert(currentTarget.checked)) setOn(currentTarget.checked);
          else currentTarget.checked = on;
        }}
      />
      {t("Expert mode: show raw data of the recognition with each photo")}
    </label>
  );
}

/** Asks for nothing unless `wanted` */
export function useRawFaces(photo: Photo | undefined, wanted: boolean): RawFace[] {
  const [raw, setRaw] = useState<{ id: string; faces: RawFace[] } | null>(null);
  const id = photo?.[0];
  useEffect(() => {
    if (!id || !wanted) return;
    let current = true;
    const timer = setTimeout(() => {
      // The photo is what counts. Without frames it looks as always.
      api.raw(id).then(({ faces }) => current && setRaw({ id, faces: faces?.found ?? [] }), () => {});
    }, DELAY);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [id, wanted]);
  return wanted && raw?.id === id ? (raw?.faces ?? []) : [];
}

/** A frame around every face that was found, with its number in the details */
export function FaceFrames({ faces, rotation }: { faces: RawFace[]; rotation: number }) {
  return (
    <>
      {faces.map((face, index) => {
        const [left, top, width, height] = turnBox(face.box, rotation);
        return (
          <div
            key={face.id}
            class={top + height > LOW ? "face-name framed above" : "face-name framed"}
            aria-hidden
            style={{ left: `${left}%`, top: `${top}%`, width: `${width}%`, height: `${height}%` }}
          >
            <span>{frameText(face, index)}</span>
          </div>
        );
      })}
    </>
  );
}

/** For example "1 · Anna · 0.71" */
export function frameText({ name, likeness }: RawFace, index: number): string {
  return [index + 1, name, likeness !== null && decimal(likeness)].filter(Boolean).join(" · ");
}

export function RawDetails({ photo }: { photo: Photo }) {
  const [raw, setRaw] = useState<RawData | "failed" | null>(null);
  useEffect(() => {
    let current = true;
    api
      .raw(photo[0])
      .catch(() => "failed" as const)
      .then((answer) => current && setRaw(answer));
    return () => {
      current = false;
    };
  }, [photo[0]]);
  if (!raw) return null;
  return (
    <>
      <dt>{t("Raw data: faces")}</dt>
      {raw === "failed" ? (
        <dd>{t("The raw data cannot be loaded at the moment.")}</dd>
      ) : raw.faces ? (
        <RawFaces {...raw.faces} />
      ) : (
        <dd>{t("There is none yet. It comes with the next run if the search for people is switched on.")}</dd>
      )}
    </>
  );
}

function RawFaces({ model, same, found }: NonNullable<RawData["faces"]>) {
  return (
    <>
      <dd>
        {count(found.length, t("face"), t("faces"))}
        <small>{t("Compared with {model}. Faces count as the same from a similarity of {same}.", { model, same: decimal(same) })}</small>
      </dd>
      {found.map((face, index) => (
        <dd key={face.id} class="raw-face">
          <FaceTile id={face.id} />
          <table>
            <caption>{t("Face {number}", { number: index + 1 })}</caption>
            <tbody>
              {rawRows(face).map(([name, values]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td>
                    {values.map((value) => (
                      <div key={value}>{value}</div>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </dd>
      ))}
    </>
  );
}

export function rawRows(face: RawFace): [string, string[]][] {
  const [left, top, width, height] = face.box.map((value) => decimal(value, 1)) as [string, string, string, string];
  const name = face.name ?? (face.namedBy ? t("Nobody to remember") : t("No name"));
  return [
    [t("Name"), face.namedBy ? [name, ORIGINS[face.namedBy]] : [name]],
    [t("Certainty that it is a face"), [decimal(face.score)]],
    [t("Size in the preview"), [t("{size} pixels", { size: face.size })]],
    [t("Position"), [t("{left} % from the left, {top} % from the top", { left, top }), `${width} % × ${height} %`]],
    [t("Group"), [face.group ? groupText(face.group) : t("None, because the photo was moved to another area")]],
    [
      t("Similarity to its group"),
      [face.likeness !== null ? decimal(face.likeness) : t("Nothing to compare with")],
    ],
    [
      t("Most similar other groups"),
      face.near.length
        ? face.near.map((group) => `${decimal(group.likeness)} · ${group.name ?? t("No name")} · ${groupText(group)}`)
        : [t("None")],
    ],
  ];
}

const groupText = ({ number, photos }: RawGroup) =>
  t("No. {number}, {photos}", { number, photos: count(photos, t("photo"), t("photos")) });
