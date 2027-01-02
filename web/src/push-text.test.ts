import { expect, test } from "vitest";
import { messageOf } from "./push-text";

test("says what a notification is about", () => {
  expect(messageOf('{"about":"memories","language":"de"}').body).toMatch("früheren Jahren");
  expect(messageOf('{"about":"run-failed","language":"en"}')).toMatchObject({ page: "#admin" });
});

test("always says something", () => {
  for (const data of ["", "null", "{}", '{"about":"toString"}']) {
    expect(messageOf(data)).toEqual({ body: "There is something new.", page: "#" });
  }
});
