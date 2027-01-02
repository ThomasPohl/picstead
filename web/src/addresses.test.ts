import { expect, test } from "vitest";
import { currentAddress } from "./addresses";

test("old addresses lead to the same pages", () => {
  expect(currentAddress("#suche?q=Favoriten&area=x")).toBe("#search?q=Favoriten&area=x");
  expect(currentAddress("#stapel?foto=ab%2F1")).toBe("#stack?photo=ab%2F1");
  expect(currentAddress("#aufraeumen?papierkorb")).toBe("#cleanup?trash");
  expect(currentAddress("#collage?thema=month%3A2027-08")).toBe("#collage?theme=month%3A2027-08");
  expect(currentAddress("#karte?1,2,3")).toBe("#map?1,2,3");
});

test("other addresses stay as they are", () => {
  for (const address of ["", "#", "#search?q=suche", "#import", "#constructor", "#stack?photo=foto="]) {
    expect(currentAddress(address)).toBe(address);
  }
});
