/** Copies of photos for other people or other apps, made on this device */
import { ApiError, type Photo, api } from "./api";
import { t } from "./i18n";

const QUALITY = 0.92;
/** Safari on phones refuses larger drawings. */
const MAX_PIXELS = 16_777_216;

/** A new picture, turned as in the app. It contains the date, but neither place nor camera. */
export async function exportCopy(photo: Photo, rotation: number, signal: AbortSignal): Promise<File> {
  const [, taken, color, isVideo] = photo;
  if (isVideo) {
    const blob = await (await api.download(photo, "original", signal)).blob();
    return new File([blob], `${exportName(photo)}.mp4`, { type: "video/mp4" });
  }
  if (!color) throw new ApiError(404);
  const blob = await draw(await pixels(photo, signal), rotation);
  const bytes = withDate(new Uint8Array(await blob.arrayBuffer()), exifDate(taken));
  return new File([bytes], `${exportName(photo)}.jpg`, { type: "image/jpeg" });
}

/** The file from the storage without any change */
export async function exportOriginal(photo: Photo, signal: AbortSignal): Promise<File> {
  const answer = await api.download(photo, "file", signal);
  const name = fileName(answer.headers.get("Content-Disposition") ?? "") || exportName(photo);
  // Phones decide by the type what can be done with a file.
  const type = TYPES[name.split(".").pop()?.toLowerCase() ?? ""] ?? "application/octet-stream";
  return new File([await answer.blob()], name, { type });
}

const TYPES: Record<string, string> = {
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  gif: "image/gif",
  webp: "image/webp",
  heic: "image/heic",
  heif: "image/heif",
  mp4: "video/mp4",
  m4v: "video/mp4",
  mov: "video/quicktime",
  avi: "video/x-msvideo",
};

/** The preview has to do if the original cannot be reached or shown. */
async function pixels(photo: Photo, signal: AbortSignal): Promise<Blob> {
  try {
    return await (await api.download(photo, "original", signal)).blob();
  } catch (error) {
    if (!(error instanceof ApiError) || ![404, 503].includes(error.status)) throw error;
    return (await api.download(photo, "preview", signal)).blob();
  }
}

async function draw(source: Blob, rotation: number): Promise<Blob> {
  const image = await createImageBitmap(source);
  const scale = Math.min(1, Math.sqrt(MAX_PIXELS / (image.width * image.height)));
  const width = Math.floor(image.width * scale);
  const height = Math.floor(image.height * scale);
  const canvas = document.createElement("canvas");
  canvas.width = rotation % 180 ? height : width;
  canvas.height = rotation % 180 ? width : height;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser cannot draw");
  // Transparent parts would turn black.
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.translate(canvas.width / 2, canvas.height / 2);
  context.rotate((rotation * Math.PI) / 180);
  context.drawImage(image, -width / 2, -height / 2, width, height);
  image.close();
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", QUALITY));
  // Frees the memory at once, which matters with many photos.
  canvas.width = canvas.height = 0;
  if (!blob) throw new Error("This browser cannot write the picture");
  return blob;
}

/** "Photo 2027-08-14 15.30.00". Colons are not allowed everywhere. */
export function exportName([, taken, , isVideo]: Photo): string {
  const date = taken.replace(/(-00)+$/, "").replace("T", " ").replaceAll(":", ".").slice(0, 19);
  return `${isVideo ? t("Video") : t("Photo")}${/^\d{4}/.test(date) && !date.startsWith("0000") ? ` ${date}` : ""}`;
}

/** Each name only once, as they may end up in the same folder. */
export function uniqueNames(files: File[]): File[] {
  const used = new Set<string>();
  return files.map((file) => {
    const dot = file.name.lastIndexOf(".");
    const [stem, ending] = dot > 0 ? [file.name.slice(0, dot), file.name.slice(dot)] : [file.name, ""];
    let name = file.name;
    for (let n = 2; used.has(name.toLowerCase()); n++) name = `${stem} (${n})${ending}`;
    used.add(name.toLowerCase());
    return name === file.name ? file : new File([file], name, { type: file.type });
  });
}

/** From a header like `attachment; filename="a.jpg"` */
export function fileName(header: string): string {
  const coded = /filename\*=utf-8''([^;]+)/i.exec(header)?.[1];
  if (coded) return decodeURIComponent(coded);
  return /filename="([^"]*)"/.exec(header)?.[1] ?? "";
}

/**
 * Null unless at least the day is known. Without a time it is noon, because other apps
 * would otherwise show the photo on the day it was shared.
 */
export function exifDate(taken: string): string | null {
  const parts = /^(\d{4})-(\d\d)-(\d\d)(?:T(\d\d:\d\d:\d\d))?/.exec(taken);
  if (!parts || parts[1] === "0000" || parts[2] === "00" || parts[3] === "00") return null;
  return `${parts[1]}:${parts[2]}:${parts[3]} ${parts[4] ?? "12:00:00"}`;
}

/** Puts a small block with the date (EXIF) into a JPEG file that has none. */
export function withDate(jpeg: Uint8Array<ArrayBuffer>, date: string | null): Uint8Array<ArrayBuffer> {
  if (!date) return jpeg;
  const text = new TextEncoder().encode(`${date}\0`);
  const TIFF = 10; // all offsets count from here
  const EXIF = 8 + 2 + 2 * 12 + 4; // after the first list with its two entries
  const TEXT = EXIF + 2 + 12 + 4;
  const block = new Uint8Array(TIFF + TEXT + text.length);
  const view = new DataView(block.buffer);
  view.setUint16(0, 0xffe1);
  view.setUint16(2, block.length - 2);
  block.set(new TextEncoder().encode("Exif\0\0MM"), 4);
  view.setUint16(TIFF + 2, 42);
  view.setUint32(TIFF + 4, 8);
  const entry = (at: number, tag: number, type: number, length: number, value: number) => {
    view.setUint16(TIFF + at, tag);
    view.setUint16(TIFF + at + 2, type);
    view.setUint32(TIFF + at + 4, length);
    view.setUint32(TIFF + at + 8, value);
  };
  view.setUint16(TIFF + 8, 2);
  entry(10, 0x0132, 2, text.length, TEXT); // DateTime
  entry(22, 0x8769, 4, 1, EXIF); // where the second list starts
  view.setUint16(TIFF + EXIF, 1);
  entry(EXIF + 2, 0x9003, 2, text.length, TEXT); // DateTimeOriginal
  block.set(text, TIFF + TEXT);

  const result = new Uint8Array(jpeg.length + block.length);
  result.set(jpeg.subarray(0, 2));
  result.set(block, 2);
  result.set(jpeg.subarray(2), 2 + block.length);
  return result;
}
