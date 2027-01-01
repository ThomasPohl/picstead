/** German names for what files say about themselves. Everything else keeps its name. */
import type { Info } from "./api";

type Entry = [section: string, name: string, value: string];

const NAMES: Record<string, string> = {
  Artist: "Fotograf",
  "By-line": "Fotograf",
  creator: "Fotograf",
  BrightnessValue: "Helligkeit",
  "Caption-Abstract": "Beschreibung",
  ImageDescription: "Beschreibung",
  description: "Beschreibung",
  City: "Stadt",
  ColorSpace: "Farbraum",
  Comment: "Kommentar",
  UserComment: "Kommentar",
  Copyright: "Copyright",
  CopyrightNotice: "Copyright",
  rights: "Copyright",
  Country: "Land",
  CreateDate: "Erstellt",
  creation_time: "Erstellt",
  DateCreated: "Erstellt",
  CreatorTool: "Programm",
  Software: "Programm",
  DateTime: "Geändert",
  ModifyDate: "Geändert",
  DateTimeDigitized: "Digitalisiert",
  DateTimeOriginal: "Aufgenommen",
  DigitalZoomRatio: "Digitalzoom",
  ExifImageHeight: "Höhe",
  ExifImageWidth: "Breite",
  ImageLength: "Höhe",
  ImageWidth: "Breite",
  ExposureBiasValue: "Belichtungskorrektur",
  ExposureTime: "Belichtungszeit",
  FNumber: "Blende",
  Flash: "Blitz",
  FocalLength: "Brennweite",
  FocalLengthIn35mmFilm: "Brennweite (Kleinbild)",
  GPSAltitude: "Höhe über dem Meer",
  GPSDateStamp: "Datum (UTC)",
  GPSImgDirection: "Blickrichtung",
  GPSLatitude: "Breitengrad",
  GPSLongitude: "Längengrad",
  GPSSpeed: "Geschwindigkeit",
  GPSTimeStamp: "Uhrzeit (UTC)",
  Headline: "Überschrift",
  ISOSpeedRatings: "ISO",
  Keywords: "Stichwörter",
  subject: "Stichwörter",
  XPKeywords: "Stichwörter",
  LensMake: "Hersteller des Objektivs",
  LensModel: "Objektiv",
  Make: "Hersteller",
  Model: "Modell",
  ObjectName: "Titel",
  title: "Titel",
  XPTitle: "Titel",
  OffsetTimeOriginal: "Zeitzone",
  "Province-State": "Region",
  Rating: "Bewertung",
  XPAuthor: "Fotograf",
  XPComment: "Kommentar",
  XPSubject: "Thema",
  bit_rate: "Bitrate",
  codec: "Codec",
  frame_rate: "Bilder pro Sekunde",
};

export function metadataName(name: string): string {
  return NAMES[name] ?? name.replace(/^com\.apple\.quicktime\./, "");
}

export function metadataValue(name: string, value: string): string {
  const amount = Number(value);
  if (!value || Number.isNaN(amount)) return value;
  const text = (digits: number) => amount.toLocaleString("de-DE", { maximumFractionDigits: digits });
  switch (name) {
    case "ExposureTime":
      return exposure(amount);
    case "FNumber":
      return `f/${text(1)}`;
    case "FocalLength":
    case "FocalLengthIn35mmFilm":
      return `${text(1)} mm`;
    case "ExposureBiasValue":
      return `${text(1)} EV`;
    case "GPSAltitude":
      return `${text(0)} m`;
    case "GPSImgDirection":
      return `${text(0)}°`;
    case "Flash":
      // The lowest bit says whether it fired, the others how it was set.
      return amount % 2 ? "Ausgelöst" : "Nicht ausgelöst";
  }
  return value;
}

function exposure(seconds: number): string {
  if (seconds <= 0) return "";
  const text = seconds < 0.3 ? `1/${Math.round(1 / seconds)}` : seconds.toLocaleString("de-DE", { maximumFractionDigits: 1 });
  return `${text} s`;
}

/** The settings of the camera in one line, for example "f/1,8 · 1/250 s · ISO 100 · 26 mm" */
export function cameraSettings(metadata: Info["metadata"]): string {
  const value = (name: string) => metadata?.find((entry) => entry[0] === "EXIF" && entry[1] === name)?.[2] ?? "";
  const iso = value("ISOSpeedRatings") || value("PhotographicSensitivity");
  const length = value("FocalLengthIn35mmFilm") || value("FocalLength");
  return [
    metadataValue("FNumber", value("FNumber")),
    metadataValue("ExposureTime", value("ExposureTime")),
    iso && `ISO ${iso}`,
    length !== "0" && metadataValue("FocalLength", length),
  ]
    .filter(Boolean)
    .join(" · ");
}

export function sections(metadata: Entry[]): [string, Entry[]][] {
  const found = new Map<string, Entry[]>();
  for (const entry of metadata) found.set(entry[0], [...(found.get(entry[0]) ?? []), entry]);
  return [...found];
}
