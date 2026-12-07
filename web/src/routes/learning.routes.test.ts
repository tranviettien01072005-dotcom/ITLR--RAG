import { beforeEach, expect, it, vi } from "vitest";
vi.mock("../db/pool", () => ({ query: vi.fn(),
  withTransaction: (fn: (q: unknown) => Promise<unknown>) => fn(
    (sql: string, params?: unknown[]) => sql.includes("pg_advisory_xact_lock") ? Promise.resolve([]) : query(sql, params)),
}));
vi.mock("../middleware/auth", () => ({ requireAuth: (_req: unknown, _res: unknown, next: () => void) => next() }));
import { query } from "../db/pool";
import { learningRouter } from "./learning.routes";

const mockedQuery = vi.mocked(query);
const request = (body: unknown) => ({ body, user: { id: 7 } });
function response() {
  const res = { status: vi.fn(), json: vi.fn() };
  res.status.mockReturnValue(res);
  return res;
}
function sqlCalls() { return mockedQuery.mock.calls.map(call => String(call[0])); }
function handler(path: string) {
  return learningRouter.stack.find(layer => layer.route?.path === path)!.route!.stack.at(-1)!.handle;
}
beforeEach(() => { mockedQuery.mockReset(); });
it("rejects incomplete diagnostics before persistence", async () => {
  const res = response();
  await handler("/api/learning/diagnostic")(request({ track: "python", goal: "Học Python", answers: [0] }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(400);
  expect(mockedQuery).not.toHaveBeenCalled();
});
it("persists server score against authenticated account and rejects client score override", async () => {
  const res = response();
  mockedQuery.mockResolvedValue([]);
  await handler("/api/learning/diagnostic")(request({ track: "python", goal: "Học Python", answers: [1, 0, 2] }) as never, res as never, vi.fn());
  expect(res.json).toHaveBeenCalledWith({ ok: true, score: 3, level: "intermediate" });
  expect(mockedQuery.mock.calls[0][1]).toEqual([7, "python", "Học Python", 3, "intermediate"]);
  const forged = response();
  await handler("/api/learning/diagnostic")(request({ track: "python", goal: "Học Python", answers: [0, 0, 0], score: 3, user_id: 8 }) as never, forged as never, vi.fn());
  expect(forged.status).toHaveBeenCalledWith(400);
});
it("rejects updates to resources outside the current real roadmap", async () => {
  mockedQuery.mockResolvedValueOnce([{ track: "python", level: "beginner" }]).mockResolvedValueOnce([]);
  const res = response();
  await handler("/api/learning/progress")(request({ course_id: 1, status: "completed", progress: 100 }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(404);
  expect(mockedQuery.mock.calls).toHaveLength(2);
});
it("updates only the authenticated user's enrollment and reflects persisted progress", async () => {
  mockedQuery.mockResolvedValueOnce([{ track: "python", level: "beginner" }])
    .mockResolvedValueOnce([{ item_id: 101, title: "Python basics", topics: "Python", level: "Beginner", status: "saved", progress: 0 }])
    .mockResolvedValueOnce([{ status: "in_progress", progress: 40 }]);
  const res = response();
  await handler("/api/learning/progress")(request({ course_id: 101, status: "in_progress", progress: 40 }) as never, res as never, vi.fn());
  expect(mockedQuery.mock.calls[2][1]).toEqual([7, 101, "in_progress", 40]);
  expect(res.json).toHaveBeenCalledWith({ ok: true, enrollment: { status: "in_progress", progress: 40 } });
});
it("ignores client-forged completion when approved lessons exist", async () => {
  mockedQuery.mockResolvedValueOnce([{ track: "python", level: "beginner" }])
    .mockResolvedValueOnce([{ item_id: 101, title: "Python basics", topics: "Python", level: "Beginner", status: "saved", progress: 0 }])
    .mockResolvedValueOnce([{ status: "in_progress", progress: 33 }]);
  const res = response();
  await handler("/api/learning/progress")(request({ course_id: 101, status: "completed", progress: 100 }) as never, res as never, vi.fn());
  expect(res.json).toHaveBeenCalledWith({ ok: true, enrollment: { status: "in_progress", progress: 33 } });
  expect(sqlCalls().some(text => text.includes("INSERT INTO enrollments (user_id, course_id, status, progress) VALUES"))).toBe(false);
});

it("reloads account goal and existing progress without exposing quiz scoring keys", async () => {
  mockedQuery.mockResolvedValueOnce([{ track: "python", goal: "Read CSV", score: 2, level: "intermediate" }])
    .mockResolvedValueOnce([{ item_id: 101, title: "Python basics", topics: "Python", level: "Beginner", status: "completed", progress: 100 }]);
  const res = { render: vi.fn(), setHeader: vi.fn() };
  await handler("/learning")({ user: { id: 7 }, query: {} } as never, res as never, vi.fn());
  const data = res.render.mock.calls[0][1];
  expect(data.profile.goal).toBe("Read CSV");
  expect(data.roadmap[0].resources[0].progress).toBe(100);
  expect(JSON.stringify(data.quiz)).not.toMatch(/correct|answer/);
  expect(mockedQuery.mock.calls[0][1]).toEqual([7]);
  expect(mockedQuery.mock.calls[1][1]?.[0]).toBe(7);
  expect(mockedQuery.mock.calls[1][1]).toContain("python");
});

it('accepts versioned six-question assessment and stores the version with answers', async () => {
  mockedQuery.mockResolvedValue([]);
  const res = response();
  await handler('/api/learning/diagnostic')(request({track:'devops', goal:'Triển khai ứng dụng', assessment_version:'v2', weekly_minutes:180, answers:[3,3,3,3,3,3]}) as never,res as never,vi.fn());
  expect(res.status).not.toHaveBeenCalledWith(400);
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({ok:true,total:6,correct_count:0,level:'beginner'}));
  const { review } = res.json.mock.calls[0][0];
  expect(review).toHaveLength(6);
  expect(review.every((item: Record<string, unknown>) => !('correct' in item))).toBe(true);
  expect(review[0].explanation).toEqual(expect.any(String));
  expect(mockedQuery.mock.calls[0][0]).toContain('survey');
  expect(mockedQuery.mock.calls[0][1]).toContain(180);
  expect(mockedQuery.mock.calls[0][1]?.some(v => typeof v === 'string' && v.includes('assessment_version'))).toBe(true);
});

it('changing the chosen track never displays the old roadmap as the new one', async () => {
  mockedQuery.mockResolvedValueOnce([{track:'python',goal:'Read CSV',score:2,level:'intermediate'}]);
  const res={render:vi.fn(),setHeader:vi.fn()};
  await handler('/learning')({user:{id:7},query:{track:'devops'}} as never,res as never,vi.fn());
  const data=res.render.mock.calls[0][1];
  expect(data.track).toBe('devops');
  expect(data.profile).toBeNull();
  expect(data.roadmap).toEqual([]);
  expect(mockedQuery).toHaveBeenCalledTimes(1);
});
