import { expect, test } from "vitest";
import { problemText } from "./admin";
import { groups } from "./albums-page";
import { ApiError, type Photo } from "./api";
import { themeSearch } from "./collage";
import { shiftText } from "./dates";
import { de } from "./de";
import { count, errorText, fileSize, monthName, photoName, takenAt } from "./format";
import { language, preferred, t } from "./i18n";
import { metadataValue } from "./metadata";
import { amount, editable, parseAmount, table } from "./meters";
import { contentName, countryName, loadNames, townName } from "./names";
import { period, tripName } from "./trip-names";

const names = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();

test("translations have the same values and spaces at the ends", () => {
  for (const [english, german] of Object.entries(de)) {
    expect(names(german), english).toEqual(names(english));
    expect([german.startsWith(" "), german.endsWith(" ")], english).toEqual([
      english.startsWith(" "),
      english.endsWith(" "),
    ]);
  }
});

test("the choice on this device comes before the language of the browser", () => {
  expect(preferred(null, "de-AT")).toBe("de");
  expect(preferred(null, "den")).toBe("en");
  expect(preferred(null, "fr")).toBe("en");
  expect(preferred("en", "de")).toBe("en");
  expect(preferred("de", "en-US")).toBe("de");
  expect(preferred("xx", "de")).toBe("de");
});

test("texts in English", () => {
  expect(language).toBe("en");
  expect(t("Album “{name}” created.", { name: "{name} $&" })).toBe("Album “{name} $&” created.");
  expect(problemText(new ApiError(409, 0, "running"))).toBe("A run is active already.");
  expect(errorText(new ApiError(429, 1))).toBe("Too many attempts. Please wait 1 second.");
  expect(shiftText(-1501)).toBe("1 day, 1 hour and 1 minute earlier");
  const photo: Photo = ["a", "2027-08-14", null, 0, 1, 1, null, null, 3, 0, 0];
  expect(photoName(photo)).toBe("Unreadable picture, 14 August 2027, stack of 3 photos");
  const album = { id: "a", name: "A", folder: "A", area: "x", date: null, photos: 1, cover: null, own: false };
  expect(groups([album])[0]?.[0]).toBe("Without date");
});

test("numbers and dates in English", () => {
  expect(count(1234, "photo", "photos")).toBe("1,234 photos");
  expect(fileSize(1_500_000)).toBe("1.5 MB");
  expect(monthName("2027-08")).toBe("August 2027");
  expect(monthName("2027-00")).toBe("2027, month unknown");
  expect(takenAt("2027-08-02T15:30:00")).toBe("2 August 2027 at 15:30");
  expect(period("2027-07-01", "2027-07-09")).toBe("1 to 9 July 2027");
  expect(metadataValue("FNumber", "1.8")).toBe("f/1.8");
});

test("meters in English", () => {
  expect(amount("24315.8", "power")).toBe("24,315.8 kWh");
  expect(parseAmount("24,315.80")).toBe("24315.80");
  expect(parseAmount("24,315")).toBe("24315");
  expect(parseAmount("24.315")).toBe("24.315");
  expect(editable("24315.8")).toBe("24315.8");
  const reading = { photo: ["a", "2027-08-14"] as unknown as Photo, value: "1.5", sure: true, fits: true };
  const text = table([{ kind: "power", register: "1.8.1", meter: null, readings: [reading] } as never]);
  expect(text.split("\r\n")[1]).toBe('2027-08-14,Electricity,"Consumption, tariff 1",,1.5,kWh,');
});

test("names of places and contents in English", async () => {
  await loadNames();
  expect(townName("Wien")).toBe("Vienna");
  expect(townName("Hallstatt")).toBe("Hallstatt");
  expect(countryName("Norwegen")).toBe("Norway");
  expect(contentName("Strand")).toBe("Beach");
  expect(contentName("constructor")).toBe("constructor");
  expect(tripName({ kind: "cruise", stops: [["Bergen", "Norwegen"], ["Kopenhagen", "Dänemark"]] })).toBe("Cruise Denmark");
  expect(themeSearch({ theme: "word:Strand" })?.q).toBe("Beach");
});
