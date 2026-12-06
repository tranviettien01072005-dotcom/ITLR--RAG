import { beforeEach, expect, it, vi } from "vitest";

const db = vi.hoisted(() => ({ query: vi.fn(), transaction: vi.fn() }));
vi.mock("../db/pool", () => ({ query: db.query, withTransaction: db.transaction }));
vi.mock("../middleware/auth", () => ({ requireAuth: (_req: unknown, _res: unknown, next: () => void) => next() }));
vi.mock("../services/realtime", () => ({ sendToUser: vi.fn() }));
import { socialRouter } from "./social.routes";
import { sendToUser } from "../services/realtime";
import type { QueryFn } from "../db/pool";

type Friendship = { requester_id: number; addressee_id: number; status: string };
let rows: Friendship[];
const locks: unknown[][] = [];
beforeEach(() => {
  rows = []; locks.length = 0; vi.mocked(sendToUser).mockClear();
  db.query.mockReset().mockImplementation(async (sql: string, args: number[]) => {
    if (sql.startsWith("SELECT 1 FROM users")) return [{}];
    if (sql.includes("SELECT requester_id, status")) return rows.filter(row =>
      (row.requester_id === args[0] && row.addressee_id === args[1]) || (row.requester_id === args[1] && row.addressee_id === args[0]));
    if (sql.startsWith("INSERT INTO friendships")) { rows.push({ requester_id: args[0], addressee_id: args[1], status: "pending" }); return [{ id: rows.length }]; }
    return [];
  });
  let lockTail = Promise.resolve();
  db.transaction.mockReset().mockImplementation(async (fn: (q: QueryFn) => Promise<unknown>) => {
    let unlock: (() => void) | undefined;
    try {
      return await fn((async (sql: string, args?: unknown[]) => {
        if (sql.includes("pg_advisory_xact_lock")) {
          locks.push(args!);
          const previous = lockTail;
          lockTail = new Promise<void>(resolve => { unlock = resolve; });
          await previous;
          return [];
        }
        return db.query(sql, args);
      }) as QueryFn);
    } finally { unlock?.(); }
  });
});

it("two simultaneous reciprocal invitations create one relationship and one notification", async () => {
  const handler = socialRouter.stack.find(layer => layer.route?.path === "/api/friends/request")!.route!.stack.at(-1)!.handle;
  const a = { json: vi.fn(), status: vi.fn().mockReturnThis() }, b = { json: vi.fn(), status: vi.fn().mockReturnThis() };
  await Promise.all([
    handler({ user: { id: 1, name: "A" }, body: { to: 2 } } as never, a as never, vi.fn()),
    handler({ user: { id: 2, name: "B" }, body: { to: 1 } } as never, b as never, vi.fn()),
  ]);
  expect(rows).toHaveLength(1);
  expect(sendToUser).toHaveBeenCalledOnce();
  expect([a, b].filter(res => res.status.mock.calls[0]?.[0] === 409)).toHaveLength(1);
  expect(locks).toEqual([[1, 2], [1, 2]]);
});
