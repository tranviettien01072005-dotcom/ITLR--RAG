import { expect, test, vi } from "vitest";
import { submitOnce } from "./catalog-publication";

const { query } = vi.hoisted(() => ({ query: vi.fn() }));
vi.mock("../db/pool", () => ({
  withTransaction: (fn: (run: typeof query) => unknown) => fn(query),
}));

test("reclaims a key if the expired request is pruned between conflict and lookup", async () => {
  query.mockResolvedValueOnce([]).mockResolvedValueOnce([])
    .mockResolvedValueOnce([{ scope: "fixture" }]).mockResolvedValueOnce([]);
  const create = vi.fn().mockResolvedValue({ id: 1 });
  expect(await submitOnce("fixture", "request", "digest", create))
    .toEqual({ conflict: false, created: true, result: { id: 1 } });
  expect(create).toHaveBeenCalledTimes(1);
});
