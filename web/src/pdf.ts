/**
 * Writes PDF files that consist of pictures. That is little enough to do without a library.
 * JPEG files go in as they are, so nothing loses quality. All lengths are in millimeters
 * from the top left corner.
 */

const POINTS = 72 / 25.4;

type Bytes = Uint8Array<ArrayBuffer>;
export type Turn = 0 | 90 | 180 | 270;

export interface Frame {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Size and number of colors, from the header of a JPEG file */
export function jpegSize(bytes: Uint8Array): { width: number; height: number; colors: number } {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (bytes.length < 4 || view.getUint16(0) !== 0xffd8) throw new Error("Not a JPEG file");
  let at = 2;
  while (at + 9 < bytes.length) {
    const marker = view.getUint16(at);
    // All kinds of frames, but not the tables with similar numbers
    if (marker >= 0xffc0 && marker <= 0xffcf && ![0xffc4, 0xffc8, 0xffcc].includes(marker)) {
      return { height: view.getUint16(at + 5), width: view.getUint16(at + 7), colors: view.getUint8(at + 9) };
    }
    at += 2 + view.getUint16(at + 2);
  }
  throw new Error("Damaged JPEG file");
}

export class Pdf {
  private readonly parts: (Bytes | string)[] = [];
  private length = 0;
  /** Where each object begins. Number 1 is the catalog and 2 the list of pages. */
  private readonly offsets: number[] = [0, 0, 0];
  private readonly pages: number[] = [];
  private drawing = "";
  private images: number[] = [];

  constructor(
    private readonly width: number,
    private readonly height: number,
  ) {
    // The second line says that the file contains more than text.
    this.write("%PDF-1.4\n");
    this.write(new Uint8Array([0x25, 0xe2, 0xe3, 0xcf, 0xd3, 0x0a]));
  }

  /** The frame is that of the turned picture. */
  image(jpeg: Bytes, { x, y, width, height }: Frame, turn: Turn = 0): void {
    const size = jpegSize(jpeg);
    const space = { 1: "/DeviceGray", 3: "/DeviceRGB" }[size.colors];
    if (!space) throw new Error("Unknown colors");
    const number = this.add(
      `<< /Type /XObject /Subtype /Image /Width ${size.width} /Height ${size.height} ` +
        `/ColorSpace ${space} /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\nstream\n`,
      jpeg,
      "\nendstream",
    );
    this.images.push(number);
    // A picture fills the square from 0 to 1, with its lower left corner at 0. Turned clockwise
    // like in the app, this corner lies elsewhere. PDF counts from the bottom.
    const [w, h, left, low] = [width, height, x, this.height - y - height].map((value) => value * POINTS) as [number, number, number, number];
    const matrix = {
      0: [w, 0, 0, h, left, low],
      90: [0, -h, w, 0, left, low + h],
      180: [-w, 0, 0, -h, left + w, low + h],
      270: [0, h, -w, 0, left + w, low],
    }[turn];
    this.drawing += `q ${matrix.map((value) => value.toFixed(3)).join(" ")} cm /I${number} Do Q\n`;
  }

  endPage(): void {
    const content = this.add(`<< /Length ${this.drawing.length} >>\nstream\n${this.drawing}\nendstream`);
    const names = this.images.map((number) => `/I${number} ${number} 0 R`).join(" ");
    this.pages.push(
      this.add(
        `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${(this.width * POINTS).toFixed(3)} ${(this.height * POINTS).toFixed(3)}] ` +
          `/Resources << /XObject << ${names} >> >> /Contents ${content} 0 R >>`,
      ),
    );
    this.drawing = "";
    this.images = [];
  }

  finish(title: string): Blob {
    const info = this.add(`<< /Title <${utf16(title)}> /Producer (Picstead) >>`);
    this.define(2, `<< /Type /Pages /Count ${this.pages.length} /Kids [${this.pages.map((page) => `${page} 0 R`).join(" ")}] >>`);
    this.define(1, "<< /Type /Catalog /Pages 2 0 R >>");
    const start = this.length;
    const entries = this.offsets.slice(1).map((offset) => `${String(offset).padStart(10, "0")} 00000 n \n`);
    this.write(`xref\n0 ${this.offsets.length}\n0000000000 65535 f \n${entries.join("")}`);
    this.write(`trailer\n<< /Size ${this.offsets.length} /Root 1 0 R /Info ${info} 0 R >>\nstartxref\n${start}\n%%EOF\n`);
    return new Blob(this.parts, { type: "application/pdf" });
  }

  private add(...content: (Bytes | string)[]): number {
    const number = this.offsets.push(0) - 1;
    this.define(number, ...content);
    return number;
  }

  private define(number: number, ...content: (Bytes | string)[]): void {
    this.offsets[number] = this.length;
    for (const part of [`${number} 0 obj\n`, ...content, "\nendobj\n"]) this.write(part);
  }

  /** Text must be ASCII, so that each character is one byte. */
  private write(part: Bytes | string): void {
    this.parts.push(part);
    this.length += part.length;
  }
}

/** Hexadecimal, for texts with any characters */
function utf16(text: string): string {
  const units = Array.from({ length: text.length }, (_, index) => text.charCodeAt(index));
  return [0xfeff, ...units].map((unit) => unit.toString(16).padStart(4, "0")).join("");
}
