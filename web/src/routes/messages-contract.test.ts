import { beforeEach, expect, it, vi } from "vitest";

const db = vi.hoisted(() => ({ query: vi.fn(), read: new Set<number>() }));
vi.mock("../db/pool", () => ({ query: db.query }));
vi.mock("../middleware/auth", () => ({ requireAuth: (_req: unknown, _res: unknown, next: () => void) => next() }));
vi.mock("../services/realtime", () => ({ sendToUser: vi.fn(), isOnline: () => false }));
import { socialRouter } from "./social.routes";
import { sendToUser } from "../services/realtime";

const messages = Array.from({ length: 425 }, (_, index) => ({
  id: index + 1, sender_id: 2, content: "fixture", shared_post_id: null, shared_course_id: null,
}));
function handler(path: string) {
  return socialRouter.stack.find(layer => layer.route?.path === path)!.route!.stack.at(-1)!.handle;
}
function response() { return { json: vi.fn(), render: vi.fn(), status: vi.fn().mockReturnThis() }; }
beforeEach(() => {
  db.read.clear(); vi.mocked(sendToUser).mockClear();
  db.query.mockReset().mockImplementation(async (sql: string, args: unknown[]) => {
    if (sql.startsWith("SELECT 1 FROM friendships")) return [{}];
    if (sql.startsWith("SELECT id, name")) return [{ id: 2, name: "Friend" }];
    if (sql.includes("FROM direct_messages") && sql.startsWith("SELECT")) {
      const cursor = Number(args[2]);
      let rows = sql.includes("id < $3") ? messages.filter(m => m.id < cursor) : sql.includes("id > $3") ? messages.filter(m => m.id > cursor) : [...messages];
      if (sql.includes("ORDER BY id DESC")) rows = rows.reverse();
      const limit = Number(/LIMIT (\d+)/.exec(sql)?.[1]) || rows.length;
      return rows.slice(0, limit);
    }
    if (sql.startsWith("UPDATE direct_messages")) {
      const ids = Array.isArray(args[2]) ? args[2] as number[] : messages.map(m => m.id);
      ids.forEach(id => db.read.add(id));
      return ids.map(id => ({ id }));
    }
    return [];
  });
});

it("opening a 425-message thread marks only the 200 rendered messages read", async () => {
  const res = response();
  await handler("/messages")({ user: { id: 1 }, query: { u: "2" } } as never, res as never, vi.fn());
  expect(res.render.mock.calls[0][1].messages.map((m: { id: number }) => m.id)).toEqual(messages.slice(-200).map(m => m.id));
  expect([...db.read]).toEqual(messages.slice(-200).map(m => m.id));
});

it("requires explicit displayed IDs and scopes read receipts to the authenticated recipient", async () => {
  const res = response();
  await handler("/api/messages/:userId/read")({ user: { id: 1 }, params: { userId: "2" }, body: { ids: [226, 227] } } as never, res as never, vi.fn());
  expect([...db.read]).toEqual([226, 227]);
  const update = db.query.mock.calls.find(call => String(call[0]).startsWith("UPDATE direct_messages"))!;
  expect(update[0]).toContain("id = ANY($3::int[])");
  expect(update[1]).toEqual([1, 2, [226, 227]]);
  expect(sendToUser).toHaveBeenCalledWith(2, "dm_read", expect.objectContaining({ by: 1, ids: [226, 227] }));
});

it.each([{}, { ids: [] }, { ids: ["1"] }, { ids: Array.from({ length: 201 }, (_, i) => i + 1) }])("rejects missing/invalid/unbounded displayed IDs: %j", async body => {
  const res = response();
  await handler("/api/messages/:userId/read")({ user: { id: 1 }, params: { userId: "2" }, body } as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(400);
  expect(db.read.size).toBe(0);
});

it("paginates all older messages across multiple pages in ascending order without gaps", async () => {
  const all = messages.slice(-200).map(m => m.id);
  let before: number | null = all[0];
  while (before !== null) {
    const res = response();
    await handler("/api/messages/:userId")({ user: { id: 1 }, params: { userId: "2" }, query: { before: String(before) } } as never, res as never, vi.fn());
    const page = res.json.mock.calls[0][0];
    expect(page.messages.map((m: { id: number }) => m.id)).toEqual([...page.messages].map(m => m.id).sort((a, b) => a - b));
    all.unshift(...page.messages.map((m: { id: number }) => m.id));
    before = page.next_before;
  }
  expect(all).toEqual(messages.map(m => m.id));
});
