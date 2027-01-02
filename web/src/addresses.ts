/** Addresses were German in earlier versions. Bookmarks with them keep working. */

const PAGES: Record<string, string> = {
  alben: "albums",
  aufgaben: "tasks",
  aufraeumen: "cleanup",
  datum: "dates",
  durchsehen: "review",
  einsortieren: "sorting",
  kameras: "cameras",
  karte: "map",
  konto: "account",
  personen: "people",
  sammlungen: "collections",
  stapel: "stack",
  suche: "search",
  verwaltung: "admin",
  zaehler: "meters",
};
const PARAMETERS: [old: RegExp, next: string][] = [
  [/^(#cleanup\?)papierkorb$/, "$1trash"],
  [/^(#stack\?)foto=/, "$1photo="],
  [/^(#collage\?)thema=/, "$1theme="],
];

/** The address that a page has today */
export function currentAddress(hash: string): string {
  const named = hash.replace(/^#(\w+)(?=\?|$)/, (all, page: string) =>
    Object.hasOwn(PAGES, page) ? `#${PAGES[page]}` : all,
  );
  return PARAMETERS.reduce((address, [old, next]) => address.replace(old, next), named);
}

/** Replaces an old address without a new entry in the history */
export function renewAddress(): void {
  const address = currentAddress(location.hash);
  if (address !== location.hash) location.replace(address);
}
