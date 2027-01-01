const LONGEST = 50;

/** Several tags may be entered at once, separated by commas. */
export function tagsOf(text: string): string[] {
  const found = new Map<string, string>();
  for (const part of text.split(",")) {
    const tag = part.trim().replace(/\s+/g, " ").slice(0, LONGEST).trim();
    if (tag && !found.has(tag.toLowerCase())) found.set(tag.toLowerCase(), tag);
  }
  return [...found.values()];
}
