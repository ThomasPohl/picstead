/** For tests: imported first, it makes the texts German. Otherwise they are English. */
Object.defineProperty(globalThis, "navigator", { value: { language: "de-DE" } });
