/** Readings of meters as text and numbers, without any page */
import type { MeterKind, MeterSeries } from "./api";
import { LOCALE, language, t } from "./i18n";

export const KINDS: Record<MeterKind, string> = { power: t("Electricity"), gas: t("Gas"), water: t("Water") };
export const UNITS: Record<MeterKind, string> = { power: "kWh", gas: "m³", water: "m³" };
/** The codes that electricity meters show next to their numbers */
export const REGISTERS: Record<string, string> = {
  "1.8.0": t("Consumption"),
  "1.8.1": t("Consumption, tariff 1"),
  "1.8.2": t("Consumption, tariff 2"),
  "2.8.0": t("Feed-in"),
  "2.8.1": t("Feed-in, tariff 1"),
  "2.8.2": t("Feed-in, tariff 2"),
};
const DAY = 86_400_000;

export function seriesName({ kind, register }: Pick<MeterSeries, "kind" | "register">): string {
  return register ? `${KINDS[kind]}, ${REGISTERS[register] ?? register}` : KINDS[kind];
}

/** With as many decimals as the meter shows */
export function amount(value: string | number, kind: MeterKind, decimals?: number): string {
  const digits = decimals ?? String(value).split(".")[1]?.length ?? 0;
  const text = Number(value).toLocaleString(LOCALE, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${text} ${UNITS[kind]}`;
}

/**
 * The number as the service wants it, or null. In German, points between groups of three
 * digits are only for reading, so that "24.315" is the same as on the page. In English, these
 * are commas.
 */
export function parseAmount(text: string): string | null {
  let clean = text.replace(/\s/g, "");
  const grouped = language === "de" ? /^\d{1,3}(\.\d{3})+(,\d+)?$/ : /^\d{1,3}(,\d{3})+(\.\d+)?$/;
  if (grouped.test(clean)) clean = clean.replaceAll(language === "de" ? "." : ",", "");
  const parts = /^(\d{1,9})(?:[.,](\d{1,3}))?$/.exec(clean);
  if (!parts) return null;
  const whole = parts[1]?.replace(/^0+(?=\d)/, "");
  return parts[2] ? `${whole}.${parts[2]}` : `${whole}`;
}

/** For the field in which somebody corrects it */
export function editable(value: string | null): string {
  return (language === "de" ? value?.replace(".", ",") : value) ?? "";
}

/** What was used between two readings */
export interface Use {
  /** Milliseconds */
  from: number;
  to: number;
  amount: number;
  perDay: number;
  /** Position of the later reading */
  index: number;
}

/** Skips readings that cannot be right, and a second one on the same day. */
export function uses({ readings }: MeterSeries): Use[] {
  const found: Use[] = [];
  let last: { time: number; value: number } | null = null;
  readings.forEach(({ photo, value, fits }, index) => {
    const time = timeOf(photo[1]);
    if (!fits || time === null) return;
    const now = { time, value: Number(value) };
    if (last && now.time - last.time < DAY / 2) return;
    if (last) {
      const used = now.value - last.value;
      const perDay = used / ((now.time - last.time) / DAY);
      found.push({ from: last.time, to: now.time, amount: used, perDay, index });
    }
    last = now;
  });
  return found;
}

/** Only if at least the day is known. Without a time it is noon. */
function timeOf(taken: string): number | null {
  if (!/^\d{4}-\d\d-\d\d/.test(taken) || taken.slice(0, 10).includes("-00")) return null;
  return new Date(taken.length > 10 ? taken : `${taken}T12:00:00`).getTime();
}

/** "3.9 kWh" per day. Small amounts need more digits. */
export function rate(perDay: number, kind: MeterKind): string {
  return amount(perDay, kind, perDay < 1 ? 2 : perDay < 100 ? 1 : 0);
}

/** A table for programs such as Excel, in the form they expect in each language */
export function table(series: MeterSeries[]): string {
  const rows = series.flatMap(({ kind, register, meter, readings }) =>
    readings.map(({ photo, value, sure, fits }) => [
      photo[1].replace("T", " "),
      KINDS[kind],
      register ? (REGISTERS[register] ?? register) : "",
      meter ?? "",
      editable(value),
      UNITS[kind],
      sure && fits ? "" : t("please check"),
    ]),
  );
  const head = [t("Date"), t("Kind"), t("Register"), t("Meter number"), t("Reading"), t("Unit"), t("Note")];
  // The mark at the start tells Excel that this is UTF-8.
  const line = (row: string[]) =>
    language === "de" ? row.join(";") : row.map((cell) => (cell.includes(",") ? `"${cell}"` : cell)).join(",");
  return `\uFEFF${[head, ...rows].map((row) => `${line(row)}\r\n`).join("")}`;
}
