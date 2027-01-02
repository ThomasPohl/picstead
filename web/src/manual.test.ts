import { expect, test } from "vitest";
import manual from "../../docs/raspberry-pi.md?raw";
import { SECTIONS } from "./manual";

test("links only to sections that the manual has", () => {
  const headings = [...manual.matchAll(/^#+ (.+)$/gm)].map(([, heading = ""]) =>
    heading.toLowerCase().replace(/[^\w\s-]/g, "").replace(/ /g, "-"),
  );
  for (const section of Object.values(SECTIONS)) expect(headings).toContain(section);
});
