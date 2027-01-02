import { useCallback, useEffect, useLayoutEffect, useState } from "preact/hooks";
import { ApiError, type Photo, type Theme, api } from "./api";
import { LAYOUT_COUNT, arrangeCells, crop, themeName, themeSearch } from "./collage";
import { randomId } from "./edits";
import { useEdits } from "./edits-hook";
import { errorText, localDate } from "./format";
import { useNotify } from "./notify";
import { searchAddress } from "./search";
import { DeliverButtons } from "./share-dialog";
import { PageHeader } from "./page-header";
import { t } from "./i18n";

const EDGE = 2400;
const GAP = 16;
const QUALITY = 0.9;

interface Picture {
  file: File;
  url: string;
}

interface Props {
  theme: string;
  onError: (error: unknown) => void;
}

/** A collage that is drawn on this device. It only becomes a file if somebody saves it. */
export function CollagePage({ theme, onError }: Props) {
  const edits = useEdits();
  const notify = useNotify();
  const [found, setFound] = useState<(Theme & { photos: Photo[] }) | null>(null);
  const [picture, setPicture] = useState<Picture | null>(null);
  const [variant, setVariant] = useState(0);
  const [layout, setLayout] = useState(() => new Date().getDate() % LAYOUT_COUNT);
  const [problem, setProblem] = useState("");
  useLayoutEffect(() => window.scrollTo(0, 0), []);

  useEffect(() => {
    const controller = new AbortController();
    setProblem("");
    // The first one is the one of the first page.
    const seed = variant ? `${localDate()}/${variant}` : localDate();
    api.collage(theme, seed, controller.signal).then(setFound, (error) => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onError(error);
      else if (error instanceof ApiError && error.status === 404) {
        setProblem(t("There are not enough photos for this at the moment."));
      } else setProblem(errorText(error));
    });
    return () => controller.abort();
  }, [theme, variant, onError]);

  useEffect(() => {
    if (!found) return;
    const controller = new AbortController();
    let url = "";
    setPicture(null);
    draw(found.photos, layout, (photo) => edits.get(photo).rotation, controller.signal).then(
      (blob) => {
        if (controller.signal.aborted) return;
        const file = new File([blob], `Collage ${themeName(found).replace(/[\\/:*?"<>|]/g, " ")}.jpg`, {
          type: "image/jpeg",
        });
        url = URL.createObjectURL(file);
        setPicture({ file, url });
      },
      (error) => {
        if (!controller.signal.aborted) setProblem(errorText(error));
      },
    );
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
    // Rotations do not change while this page is open.
  }, [found, layout]);

  async function hide() {
    const change = (hidden: boolean) => api.hideTheme({ id: randomId(), theme, hidden });
    try {
      await change(true);
      notify({
        text: t("This will not be suggested to you any more."),
        undo: () => void change(false).catch((error) => notify({ text: errorText(error) })),
      });
      location.hash = "";
    } catch (error) {
      setProblem(errorText(error));
    }
  }

  const search = found && themeSearch(found);
  return (
    <main class="collage" aria-busy={!picture && !problem}>
      <PageHeader title={found ? themeName(found) : t("Collage")} back={["#", t("Photos")]} />
      {problem && (
        <p role="alert" class="warning">
          {problem}
        </p>
      )}
      <div class="picture">{picture && <img src={picture.url} alt={t("Collage of {value} photos", { value: found?.photos.length ?? 0 })} />}</div>
      <p class="actions">
        <DeliverButtons files={picture && [picture.file]} onProblem={setProblem} />
        <button type="button" onClick={() => setVariant(variant + 1)}>
          {t("Other photos")}
        </button>
        <button type="button" onClick={() => setLayout((layout + 1) % LAYOUT_COUNT)}>
          {t("Other layout")}
        </button>
        {search && (
          <a class="button" href={searchAddress(search)}>
            {t("All photos for this")}
          </a>
        )}
        <button type="button" onClick={() => void hide()}>
          {t("Do not suggest any more")}
        </button>
      </p>
      <p class="dim">{t("The collage is made on this device. Share or download it to keep it.")}</p>
    </main>
  );
}

async function draw(
  photos: Photo[],
  layout: number,
  rotationOf: (photo: string) => number,
  signal: AbortSignal,
): Promise<Blob> {
  const images = await Promise.all(
    photos.map(async (photo) => {
      const answer = await api.download(photo, "preview", signal);
      return upright(await createImageBitmap(await answer.blob()), rotationOf(photo[0]));
    }),
  );
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = EDGE;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser cannot draw");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, EDGE, EDGE);
  context.imageSmoothingQuality = "high";
  const step = (EDGE - GAP) / 3;
  const cells = arrangeCells(layout, images.map(({ width, height }) => width / height));
  images.forEach((image, index) => {
    const cell = cells[index];
    if (!cell) return;
    const [x, y, width, height] = cell.map((value) => value * step) as [number, number, number, number];
    const frame = [x + GAP, y + GAP, width - GAP, height - GAP] as const;
    const part = crop(image.width, image.height, frame[2] / frame[3]);
    context.drawImage(image, ...part, ...frame);
    // Frees the memory at once.
    if (image instanceof ImageBitmap) image.close();
    else image.width = image.height = 0;
  });
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", QUALITY));
  canvas.width = canvas.height = 0;
  if (!blob) throw new Error("This browser cannot write the picture");
  return blob;
}

/** Turned as in the app */
function upright(image: ImageBitmap, rotation: number): ImageBitmap | HTMLCanvasElement {
  if (!rotation) return image;
  const canvas = document.createElement("canvas");
  canvas.width = rotation % 180 ? image.height : image.width;
  canvas.height = rotation % 180 ? image.width : image.height;
  const context = canvas.getContext("2d");
  if (!context) return image;
  context.translate(canvas.width / 2, canvas.height / 2);
  context.rotate((rotation * Math.PI) / 180);
  context.drawImage(image, -image.width / 2, -image.height / 2);
  image.close();
  return canvas;
}

/** On the page of the account: what somebody does not want to see, to change that again */
export function HiddenThemes({ onError }: { onError: (error: unknown) => void }) {
  const [themes, setThemes] = useState<string[]>([]);
  const load = useCallback(() => api.hiddenThemes().then(setThemes, onError), [onError]);
  useEffect(() => void load(), [load]);
  if (!themes.length) return null;
  return (
    <section>
      <h2>{t("Hidden suggestions")}</h2>
      <ul>
        {themes.map((theme) => (
          <li key={theme}>
            {themeName({ theme })}
            <button
              type="button"
              onClick={() =>
                void api.hideTheme({ id: randomId(), theme, hidden: false }).then(load, onError)
              }
            >
              {t("Show again")}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
