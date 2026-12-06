import { beforeEach, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  query: vi.fn(),
  txQuery: vi.fn(),
  tx: vi.fn(),
}));

vi.mock("../db/pool", () => ({
  query: mocks.query,
  withTransaction: (fn: (q: unknown) => Promise<unknown>) => mocks.tx(fn),
}));

import {
  abortRun,
  registerRun,
  repairStaleRuns,
  unregisterRun,
} from "./journey";

beforeEach(() => {
  mocks.query.mockReset();
  mocks.txQuery.mockReset();
  mocks.tx.mockReset();
  mocks.tx.mockImplementation((fn: (q: unknown) => Promise<unknown>) => fn(mocks.txQuery));
});

it("repairs the run, submission and task together after a restart", async () => {
  mocks.txQuery.mockResolvedValueOnce([{ id: 9, task_id: 5, submission_id: 11 }]);
  mocks.txQuery.mockResolvedValue([]);

  await repairStaleRuns(7);

  const calls = mocks.txQuery.mock.calls.map((call) => String(call[0]));
  expect(calls[0]).toContain("UPDATE agent_runs");
  expect(calls[0]).toContain("RETURNING id, task_id, submission_id");
  expect(calls[0]).toContain("started_at < $3");
  expect(calls[1]).toContain("UPDATE task_submissions SET status = 'failed'");
  expect(calls[1]).toContain("status = 'evaluating'");
  expect(calls[2]).toContain("UPDATE plan_tasks t SET state = 'in_progress'");
  expect(calls[2]).toContain("NOT EXISTS");
  expect(calls[2]).toContain("t.state = 'submitted'");
  // A prior needs_revision keeps current_submission_id non-null; it must not
  // block reverting a task whose in-flight submission was interrupted.
  expect(calls[2]).not.toContain("current_submission_id IS NULL");

  expect(mocks.txQuery.mock.calls[1][1]).toEqual([[11]]);
  expect(mocks.txQuery.mock.calls[2][1]).toEqual([[5]]);
  expect(mocks.tx).toHaveBeenCalledTimes(1);
});

it("does nothing when there is no stale run", async () => {
  mocks.txQuery.mockResolvedValueOnce([]);

  await repairStaleRuns(7);

  expect(mocks.txQuery).toHaveBeenCalledTimes(1);
  expect(mocks.tx).toHaveBeenCalledTimes(1);
});

it("excludes runs this process is actively executing", async () => {
  const abort = vi.fn();
  registerRun(42, 7, abort);
  try {
    mocks.txQuery.mockResolvedValueOnce([]);
    await repairStaleRuns(7);
    expect(mocks.txQuery.mock.calls[0][1][1]).toEqual([42]);
  } finally {
    unregisterRun(42);
  }
});

it("only aborts a run for its owner", () => {
  const abort = vi.fn();
  registerRun(43, 8, abort);
  try {
    expect(abortRun(43, 7)).toBe(false);
    expect(abort).not.toHaveBeenCalled();
    expect(abortRun(43, 8)).toBe(true);
    expect(abort).toHaveBeenCalledTimes(1);
  } finally {
    unregisterRun(43);
  }
});
