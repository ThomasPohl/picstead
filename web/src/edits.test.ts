import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ApiError, api } from "./api";
import { Edits } from "./edits";

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(api, "edits").mockResolvedValue({ a: { rotation: 90 } });
  vi.spyOn(api, "change").mockResolvedValue();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

test("changes show at once and are sent in order", async () => {
  const edits = new Edits();
  await edits.load();
  expect(edits.get("a")).toEqual({ favorite: 0, rotation: 90 });
  const done = [edits.change("a", "rotation", 180), edits.change("a", "rotation", 270)];
  expect(edits.get("a").rotation).toBe(270);
  await Promise.all(done);
  expect(edits.get("a")).toEqual({ favorite: 0, rotation: 270 });
  expect(vi.mocked(api.change).mock.calls.map(([change]) => change.value)).toEqual([180, 270]);
});

test("the same change is sent again after a network problem", async () => {
  vi.mocked(api.change).mockRejectedValueOnce(new ApiError(0));
  const edits = new Edits();
  const done = edits.change("a", "favorite", 1);
  await vi.runAllTimersAsync();
  await done;
  const [first, second] = vi.mocked(api.change).mock.calls;
  expect(first?.[0].id).toMatch(/^[0-9a-f]{32}$/);
  expect(second).toEqual(first);
  expect(edits.get("a").favorite).toBe(1);
});

test("a change that cannot be saved is taken back", async () => {
  vi.mocked(api.change).mockRejectedValue(new ApiError(404));
  const edits = new Edits();
  const done = edits.change("a", "favorite", 1);
  expect(edits.get("a").favorite).toBe(1);
  await expect(done).rejects.toThrow();
  expect(edits.get("a").favorite).toBe(0);
  expect(api.change).toHaveBeenCalledTimes(1);
});

test("an old answer does not hide a saved change", async () => {
  let answer: (edits: Record<string, never>) => void = () => {};
  vi.mocked(api.edits).mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
  vi.mocked(api.edits).mockResolvedValueOnce({ a: { favorite: 1 } });
  const edits = new Edits();
  const loading = edits.load();
  await edits.change("a", "favorite", 1);
  answer({});
  await loading;
  expect(edits.get("a").favorite).toBe(1);
  expect(api.edits).toHaveBeenCalledTimes(2);
});
