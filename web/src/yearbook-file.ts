/** Makes the PDF file of the review of a year on this device */
import { type Photo, type YearChapter, api } from "./api";
import { type Frame, Pdf, type Turn } from "./pdf";
import { FORMATS, type Format, MARGIN, TITLE, arrange, aspectOf, chapterDates, chapterName, pagesOf } from "./yearbook";

const DOTS = 300 / 25.4; // per millimeter
const FONT = "system-ui, sans-serif";

interface Book {
  title: string;
  format: Format;
  chapters: { chapter: YearChapter; photos: Photo[] }[];
  rotationOf: (photo: string) => number;
  onProgress: (done: number) => void;
  signal: AbortSignal;
}

export async function makeBook({ title, format, chapters, rotationOf, onProgress, signal }: Book): Promise<File> {
  const { width, height } = FORMATS[format];
  const pdf = new Pdf(width, height);
  let done = 0;

  const load = async (photo: Photo) => {
    const answer = await api.download(photo, "preview", signal);
    return new Uint8Array(await answer.arrayBuffer());
  };
  async function place(photos: Photo[], space: Frame) {
    const turns = photos.map(([id]) => rotationOf(id));
    const frames = arrange(photos.map((photo, index) => aspectOf(photo, turns[index] ?? 0)), space);
    const files = await Promise.all(photos.map(load));
    files.forEach((file, index) => {
      const frame = frames[index];
      if (frame) pdf.image(file, frame, (turns[index] ?? 0) as Turn);
    });
    signal.throwIfAborted();
  }

  const space = { x: MARGIN, y: MARGIN, width: width - 2 * MARGIN, height: height - 2 * MARGIN };
  const all = chapters.flatMap(({ photos }) => photos);
  const cover =
    all.find((photo) => aspectOf(photo, rotationOf(photo[0])) > 1.2) ?? all[0];
  if (cover) {
    const headline = 34;
    await place([cover], { ...space, height: space.height - headline });
    const text = await drawText(title, 16, 700, space.width);
    pdf.image(text.file, { ...text, x: (width - text.width) / 2, y: height - MARGIN - headline + 10 });
    pdf.endPage();
  }
  for (const { chapter, photos } of chapters) {
    for (const [number, page] of pagesOf(photos).entries()) {
      let rest: Frame = space;
      if (number === 0) {
        const name = await drawText(chapterName(chapter), 8, 700, space.width * 0.65);
        pdf.image(name.file, { ...name, x: MARGIN, y: MARGIN });
        const dates = chapterDates(chapter);
        if (dates) {
          const text = await drawText(dates, 4.5, 400, space.width * 0.33);
          pdf.image(text.file, { ...text, x: width - MARGIN - text.width, y: MARGIN + name.height - text.height - 1 });
        }
        rest = { ...space, y: space.y + TITLE, height: space.height - TITLE };
      }
      await place(page, rest);
      pdf.endPage();
      done += page.length;
      onProgress(done);
    }
  }
  const name = title.replace(/[\\/:*?"<>|]/g, " ").trim() || "Picstead";
  return new File([pdf.finish(title)], `${name}.pdf`, { type: "application/pdf" });
}

interface Drawn {
  file: Uint8Array<ArrayBuffer>;
  width: number;
  height: number;
}

/**
 * Text as a picture, because the fonts that every PDF reader has lack many characters. Becomes
 * smaller if it is too long. The size is the height of the font.
 */
async function drawText(text: string, size: number, weight: number, most: number): Promise<Drawn> {
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser cannot draw");
  const font = (size: number) => `${weight} ${size * DOTS}px ${FONT}`;
  context.font = font(size);
  const fitting = size * Math.min(1, (most * DOTS) / context.measureText(text).width);
  context.font = font(fitting);
  // The context forgets everything when the size changes.
  canvas.width = Math.max(1, Math.ceil(context.measureText(text).width));
  canvas.height = Math.ceil(fitting * DOTS * 1.35);
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#101415";
  context.font = font(fitting);
  context.textBaseline = "middle";
  context.fillText(text, 0, canvas.height / 2);
  const blob = await new Promise<Blob | null>((ready) => canvas.toBlob(ready, "image/jpeg", 0.95));
  if (!blob) throw new Error("This browser cannot write the picture");
  return {
    file: new Uint8Array(await blob.arrayBuffer()),
    width: canvas.width / DOTS,
    height: canvas.height / DOTS,
  };
}
