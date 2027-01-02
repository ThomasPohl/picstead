/** German names for what files say about themselves. Everything else keeps its name. */
import type { Info } from "./api";
import { LOCALE, t } from "./i18n";

type Entry = [section: string, name: string, value: string];

const NAMES: Record<string, string> = {
  Artist: t("Photographer"),
  "By-line": t("Photographer"),
  creator: t("Photographer"),
  BrightnessValue: t("Brightness"),
  "Caption-Abstract": t("Description"),
  ImageDescription: t("Description"),
  description: t("Description"),
  City: t("City"),
  ColorSpace: t("Color space"),
  Comment: t("Comment"),
  UserComment: t("Comment"),
  Copyright: t("Copyright"),
  CopyrightNotice: t("Copyright"),
  rights: t("Copyright"),
  Country: t("Country"),
  CreateDate: t("Created"),
  creation_time: t("Created"),
  DateCreated: t("Created"),
  CreatorTool: t("Program"),
  Software: t("Program"),
  DateTime: t("Changed"),
  ModifyDate: t("Changed"),
  DateTimeDigitized: t("Digitized"),
  DateTimeOriginal: t("Taken"),
  DigitalZoomRatio: t("Digital zoom"),
  ExifImageHeight: t("Height"),
  ExifImageWidth: t("Width"),
  ImageLength: t("Height"),
  ImageWidth: t("Width"),
  ExposureBiasValue: t("Exposure compensation"),
  ExposureTime: t("Exposure time"),
  FNumber: t("Aperture"),
  Flash: t("Flash"),
  FocalLength: t("Focal length"),
  FocalLengthIn35mmFilm: t("Focal length (35 mm)"),
  GPSAltitude: t("Altitude"),
  GPSDateStamp: t("Date (UTC)"),
  GPSImgDirection: t("Viewing direction"),
  GPSLatitude: t("Latitude"),
  GPSLongitude: t("Longitude"),
  GPSSpeed: t("Speed"),
  GPSTimeStamp: t("Time (UTC)"),
  Headline: t("Headline"),
  ISOSpeedRatings: "ISO",
  Keywords: t("Keywords"),
  subject: t("Keywords"),
  XPKeywords: t("Keywords"),
  LensMake: t("Lens manufacturer"),
  LensModel: t("Lens"),
  Make: t("Manufacturer"),
  Model: t("Model"),
  ObjectName: t("Title"),
  title: t("Title"),
  XPTitle: t("Title"),
  OffsetTimeOriginal: t("Time zone"),
  "Province-State": t("Region"),
  Rating: t("Rating"),
  XPAuthor: t("Photographer"),
  XPComment: t("Comment"),
  XPSubject: t("Subject"),
  bit_rate: t("Bit rate"),
  codec: t("Codec"),
  frame_rate: t("Frames per second"),
};

export function metadataName(name: string): string {
  return NAMES[name] ?? name.replace(/^com\.apple\.quicktime\./, "");
}

export function metadataValue(name: string, value: string): string {
  const amount = Number(value);
  if (!value || Number.isNaN(amount)) return value;
  const text = (digits: number) => amount.toLocaleString(LOCALE, { maximumFractionDigits: digits });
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
      return amount % 2 ? t("Fired") : t("Did not fire");
  }
  return value;
}

function exposure(seconds: number): string {
  if (seconds <= 0) return "";
  const text = seconds < 0.3 ? `1/${Math.round(1 / seconds)}` : seconds.toLocaleString(LOCALE, { maximumFractionDigits: 1 });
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
