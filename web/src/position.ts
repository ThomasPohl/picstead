/** Reads "48.9167, 8.5333" as map apps copy it, also "48,9167 8,5333". null if it is none. */
export function positionOf(text: string): { latitude: number; longitude: number } | null {
  const match = /^\s*\(?(-?\d{1,2}[.,]\d+)°?\s*[,;\s]\s*(-?\d{1,3}[.,]\d+)°?\)?\s*$/.exec(text);
  const [latitude = Number.NaN, longitude = Number.NaN] = (match?.slice(1) ?? []).map((part) =>
    Number(part.replace(",", ".")),
  );
  return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 ? { latitude, longitude } : null;
}
