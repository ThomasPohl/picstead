/** Whether this device also shows what the nightly run has calculated. Off until somebody asks. */
const STORAGE = "picstead-expert";

export function isExpert(): boolean {
  try {
    return localStorage.getItem(STORAGE) === "1";
  } catch {
    return false;
  }
}

/** False if the browser stores nothing, so the choice has no effect. */
export function setExpert(on: boolean): boolean {
  try {
    if (on) localStorage.setItem(STORAGE, "1");
    else localStorage.removeItem(STORAGE);
    return true;
  } catch {
    return false;
  }
}
