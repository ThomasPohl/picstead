import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ApiError, api } from "./api";
import { Library, unpack } from "./library";

const listener = { changed: vi.fn(), outdated: vi.fn(), failed: vi.fn() };
const key = (number: number) => ({ month: "2027-08", number });

function packOf(...lengths: number[]): ArrayBuffer {
  const bytes = lengths.flatMap((length) => [0, 0, 0, length, ...Array(length).fill(7)]);
  return new Uint8Array(bytes).buffer;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(api, "year").mockResolvedValue({
    run: "1",
    photos: [["a", "2027-08-01", "ffffff", 0, 4, 3, null, null, 0, 0, 0]],
    packs: { "2027-08": Array.from({ length: 60 }, (_, number) => `v${number}`) },
  });
  vi.spyOn(api, "pack").mockImplementation(async () => packOf(3, 0));
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
  vi.useRealTimers();
});

test("a pack is split into its tiles", () => {
  expect(unpack(packOf(3, 0, 5)).map((tile) => tile?.size)).toEqual([3, undefined, 5]);
});

test("the year comes first, then its tiles", async () => {
  const library = new Library("1", api, listener);
  library.want([key(0)]);
  await vi.runAllTimersAsync();
  expect(library.photo("2027-08", 0)?.[0]).toBe("a");
  expect(library.tile("2027-08", 0)).toMatch(/^blob:/);
  expect(library.tile("2027-08", 1)).toBeNull();
  expect(api.year).toHaveBeenCalledTimes(1);
});

test("tiles that are no longer needed are cancelled", async () => {
  const signals: AbortSignal[] = [];
  vi.mocked(api.pack).mockImplementation((_month, _number, _version, signal) => {
    signals.push(signal);
    return new Promise(() => {});
  });
  const library = new Library("1", api, listener);
  library.want([key(0)]);
  await vi.runAllTimersAsync();
  library.want([key(9)]);
  expect(signals.map((signal) => signal.aborted)).toEqual([true, false]);
});

test("memory for tiles is limited", async () => {
  const revoke = vi.spyOn(URL, "revokeObjectURL");
  const library = new Library("1", api, listener);
  for (let number = 0; number < 50; number++) {
    library.want([key(number)]);
    await vi.runAllTimersAsync();
  }
  expect(library.tile("2027-08", 0)).toBeUndefined();
  expect(library.tile("2027-08", 4900)).toBeDefined();
  expect(revoke).toHaveBeenCalled();
});

test("a newer index is reported once", async () => {
  vi.mocked(api.pack).mockRejectedValue(new ApiError(409));
  const library = new Library("1", api, listener);
  library.want([key(0), key(1), key(2)]);
  await vi.runAllTimersAsync();
  expect(listener.outdated).toHaveBeenCalledTimes(1);
});

test("network problems are retried", async () => {
  vi.mocked(api.pack).mockRejectedValueOnce(new ApiError(0));
  const library = new Library("1", api, listener);
  library.want([key(0)]);
  await vi.runAllTimersAsync();
  expect(library.tile("2027-08", 0)).toBeDefined();
  expect(listener.failed).not.toHaveBeenCalled();
});

test("an ended session leads to the sign-in", async () => {
  vi.mocked(api.year).mockRejectedValue(new ApiError(401));
  const library = new Library("1", api, listener);
  library.want([key(0)]);
  await vi.runAllTimersAsync();
  expect(listener.failed).toHaveBeenCalledTimes(1);
});
