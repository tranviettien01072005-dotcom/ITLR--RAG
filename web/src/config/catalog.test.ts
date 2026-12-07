import path from "node:path";
import { afterEach, expect, test, vi } from "vitest";

afterEach(() => vi.unstubAllEnvs());

test("relative catalog paths are rooted at the Web directory regardless of cwd", async () => {
  vi.stubEnv("ITEMS_CSV", "../var/data/isolate.csv");
  vi.resetModules();
  const { ITEMS_CSV } = await import("./catalog");
  expect(ITEMS_CSV).toBe(path.resolve(__dirname, "../../../var/data/isolate.csv"));
});
