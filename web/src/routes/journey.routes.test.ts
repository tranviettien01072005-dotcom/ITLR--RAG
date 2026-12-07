import { beforeEach, expect, it, vi } from "vitest";

vi.mock("../db/pool", () => ({
  query: vi.fn(),
  withTransaction: (fn: (q: unknown) => Promise<unknown>) => fn(
    (sql: string, params?: unknown[]) => query(sql, params),
  ),
}));
vi.mock("../middleware/auth", () => ({
  requireAuth: (_req: unknown, _res: unknown, next: () => void) => next(),
}));
vi.mock("../services/recommender", () => ({
  AgentHttpError: class AgentHttpError extends Error {},
  recommender: { agentPlan: vi.fn(), agentEvaluate: vi.fn(), agentCoach: vi.fn() },
}));
vi.mock("../services/journey", async () => {
  const actual = await vi.importActual<typeof import("../services/journey")>("../services/journey");
  return {
    ...actual,
    loadJourneyState: vi.fn().mockResolvedValue({
      profile: null, plan: null, milestones: [], tasks: [], currentTask: null,
      currentMilestone: null, currentSubmission: null, submissions: [], evaluation: null,
      messages: [], runs: [], pendingRun: null,
      progress: { passed: 0, total: 0, percent: 0 }, evidence: [],
    }),
  };
});

import { query } from "../db/pool";
import { recommender } from "../services/recommender";
import { digestOf, journeyRouter, startDigest } from "./journey.routes";

const db = vi.mocked(query);
const agentEvaluate = vi.mocked(recommender.agentEvaluate);
const agentCoach = vi.mocked(recommender.agentCoach);

function handler(path: string) {
  return journeyRouter.stack.find((layer) => layer.route?.path === path)!.route!.stack.at(-1)!.handle;
}

function request(body: unknown, params: Record<string, string> = {}) {
  return { body, params, user: { id: 7 }, ip: "127.0.0.1", once: vi.fn(), off: vi.fn() };
}

function response() {
  const res = {
    status: vi.fn(), json: vi.fn(), render: vi.fn(), setHeader: vi.fn(),
    once: vi.fn(), off: vi.fn(), writableEnded: true, headersSent: false,
  };
  res.status.mockReturnValue(res);
  return res;
}

const uuid = () => "11111111-1111-4111-8111-111111111111";

it.each([
  ["second", "404", true],
  ["404", "404", false],
  ["second", "422", false],
] as const)("records ISBN transfer evidence independently (%s, %s)", async (match, missing, passed) => {
  db.mockReset().mockResolvedValueOnce([{ id: 5 }]).mockResolvedValueOnce([]);
  const res = response();
  await handler("/api/journey/tasks/:id/isbn")(request({ match, missing }, { id: "5" }) as never, res as never, vi.fn());
  expect(db.mock.calls[0][0]).toContain("t.state = 'passed'");
  expect(db.mock.calls[0][1]).toEqual([5, 7]);
  expect(JSON.parse(db.mock.calls[1][1]![3] as string)).toEqual({ kind: "isbn_transfer_v1", match, missing, passed });
  expect(res.json).toHaveBeenCalledWith({ ok: true, passed });
});

it("rejects ISBN attempts for locked or unowned tasks before writing", async () => {
  db.mockReset().mockResolvedValueOnce([]);
  const res = response();
  await handler("/api/journey/tasks/:id/isbn")(request({ match: "second", missing: "404" }, { id: "5" }) as never, res as never, vi.fn());
  expect(db).toHaveBeenCalledTimes(1);
  expect(res.status).toHaveBeenCalledWith(404);
});

const taskRow = {
  id: 5, plan_id: 3, milestone_id: 2, position: 1, slug: "first-post-endpoint",
  title: "Dựng API", brief: "Tạo endpoint POST", deliverable: "main.py",
  estimated_minutes: 60, acceptance_criteria: [{ id: "route-post", label: "Có POST", kind: "route", target: "POST /expenses", required: true }],
  evidence_requirements: ["decorator"], hint_ladder: ["hint"], resources: [],
  state: "available", current_submission_id: null, updated_at: new Date(),
  goal: "Tự xây API", level: "beginner", plan_status: "active", milestone_position: 1,
};

const planInput = {
  goal: "Tự xây API chi tiêu", weekly_minutes: 300, self_rating: 1,
  experience: "", answers: [0, 1, 2], track: "python" as const,
};

const passedEvaluation = {
  outcome: "passed" as const,
  summary: "Đạt tất cả tiêu chí bắt buộc.",
  criteria: [{ id: "route-post", label: "Có POST", required: true, status: "pass", reason: "Thấy", evidence: [] }],
  execution: "not_run" as const, runtime_verified: false,
  analysis_mode: "static_ast" as const, feedback_mode: "rule_based" as const,
  model_note: "", limits: ["review tĩnh"], injection_suspected: false,
  next_step: { kind: "next_task" as const, title: "Tiếp", detail: "Tiếp" },
};

const coachResult = {
  answer: "Hãy khai báo endpoint trước.", mode: "template" as const, basis: "task" as const,
  evidence_status: "none" as const, citations: [], citation_status: "not_applicable" as const,
  history_used: false, limits: ["review tĩnh"],
};

beforeEach(() => {
  db.mockReset();
  agentEvaluate.mockReset();
  agentCoach.mockReset();
});

it("rejects an invalid goal before touching the database", async () => {
  const res = response();
  await handler("/api/journey/start")(request({ goal: "x", weekly_minutes: 60, self_rating: 1, answers: [0, 1, 2], request_id: uuid() }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(400);
  expect(db).not.toHaveBeenCalled();
});

it("replays an already completed plan request with its plan id", async () => {
  db.mockResolvedValueOnce([{
    id: 1, kind: "plan", status: "succeeded", input_digest: startDigest(planInput),
  }]);
  db.mockResolvedValueOnce([{ id: 42 }]);
  const res = response();
  await handler("/api/journey/start")(request({ ...planInput, request_id: uuid() }) as never, res as never, vi.fn());
  expect(res.json).toHaveBeenCalledWith({ ok: true, duplicate: true, plan_id: 42 });
  expect(db).toHaveBeenCalledTimes(2);
});

it("rejects the same start key with a different goal", async () => {
  db.mockResolvedValueOnce([{
    id: 1, kind: "plan", status: "succeeded", input_digest: startDigest(planInput),
  }]);
  const res = response();
  await handler("/api/journey/start")(
    request({ ...planInput, goal: "Mục tiêu hoàn toàn khác", request_id: uuid() }) as never,
    res as never, vi.fn(),
  );
  expect(res.status).toHaveBeenCalledWith(409);
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({ error: "idempotency_conflict" }));
});

it("does not let user A submit into user B's task", async () => {
  db.mockResolvedValueOnce([]);
  const res = response();
  await handler("/api/journey/tasks/:id/submit")(request({ content: "print(1)", language: "python", request_id: uuid() }, { id: "5" }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(404);
  expect(db.mock.calls[0][1]).toEqual([5, 7]);
});

it("refuses locked and already passed tasks", async () => {
  db.mockResolvedValueOnce([{ ...taskRow, state: "locked" }]);
  db.mockResolvedValue([]);
  const locked = response();
  await handler("/api/journey/tasks/:id/submit")(request({ content: "x", request_id: uuid() }, { id: "5" }) as never, locked as never, vi.fn());
  expect(locked.status).toHaveBeenCalledWith(409);

  db.mockReset();
  db.mockResolvedValueOnce([{ ...taskRow, state: "passed" }]);
  db.mockResolvedValue([]);
  const passed = response();
  await handler("/api/journey/tasks/:id/submit")(request({ content: "x", request_id: uuid() }, { id: "5" }) as never, passed as never, vi.fn());
  expect(passed.status).toHaveBeenCalledWith(409);
});

it("records needs_revision without granting a pass", async () => {
  db.mockImplementation(async (sql: string) => {
    const text = String(sql);
    if (text.includes("FROM plan_tasks t")) return [taskRow];
    if (text.includes("FROM task_submissions") && text.includes("idempotency_key")) return [];
    if (text.includes("FROM agent_runs WHERE user_id")) return [];
    if (text.includes("SELECT state FROM plan_tasks WHERE id = $1 FOR UPDATE")) return [{ state: "available" }];
    if (text.includes("COALESCE(MAX(attempt)")) return [{ attempt: 1 }];
    if (text.includes("INSERT INTO task_submissions")) return [{ id: 11, attempt: 1 }];
    if (text.includes("INSERT INTO agent_runs")) return [{ id: 22 }];
    if (text.includes("SELECT status FROM agent_runs WHERE id = $1 FOR UPDATE")) return [{ status: "running" }];
    if (text.includes("count(*)::int AS total")) return [{ total: 2, passed: 0 }];
    return [];
  });
  agentEvaluate.mockResolvedValueOnce({
    ok: true,
    result: {
      outcome: "needs_revision",
      summary: "Chưa thấy endpoint POST.",
      criteria: [{ id: "route-post", label: "Có POST", required: true, status: "fail", reason: "Thiếu", evidence: [] }],
      execution: "not_run", analysis_mode: "static_ast", feedback_mode: "rule_based",
      model_note: "", limits: ["review tĩnh"], injection_suspected: false,
      next_step: { kind: "revise", title: "Sửa bài", detail: "Thêm endpoint" },
    },
    error: null,
    steps: [{ seq: 1, tool: "analyze_submission", status: "succeeded", duration_ms: 3, summary: "", error_code: "" }],
  });
  const res = response();
  await handler("/api/journey/tasks/:id/submit")(request({ content: "print(1)", language: "python", request_id: uuid() }, { id: "5" }) as never, res as never, vi.fn());
  expect(res.json).toHaveBeenCalled();
  const payload = res.json.mock.calls[0][0];
  expect(payload.evaluation.outcome).toBe("needs_revision");
  const stateUpdate = db.mock.calls.find((call) => String(call[0]).includes("UPDATE plan_tasks SET state = $1"));
  expect(stateUpdate?.[1]?.[0]).toBe("needs_revision");
});

it("rejects an agent that claims passed while a required criterion failed", async () => {
  db.mockImplementation(async (sql: string) => {
    const text = String(sql);
    if (text.includes("FROM plan_tasks t")) return [taskRow];
    if (text.includes("FROM task_submissions") && text.includes("idempotency_key")) return [];
    if (text.includes("FROM agent_runs WHERE user_id")) return [];
    if (text.includes("SELECT state FROM plan_tasks WHERE id = $1 FOR UPDATE")) return [{ state: "available" }];
    if (text.includes("COALESCE(MAX(attempt)")) return [{ attempt: 1 }];
    if (text.includes("INSERT INTO task_submissions")) return [{ id: 11, attempt: 1 }];
    if (text.includes("INSERT INTO agent_runs")) return [{ id: 22 }];
    return [];
  });
  agentEvaluate.mockResolvedValueOnce({
    ok: true,
    result: {
      outcome: "passed",
      summary: "Đạt",
      criteria: [{ id: "route-post", label: "Có POST", required: true, status: "fail", reason: "Thiếu", evidence: [] }],
      execution: "not_run", analysis_mode: "static_ast", feedback_mode: "rule_based",
      model_note: "", limits: [], injection_suspected: false,
      next_step: { kind: "next_task", title: "Tiếp", detail: "Tiếp" },
    },
    error: null,
    steps: [],
  });
  const res = response();
  await handler("/api/journey/tasks/:id/submit")(request({ content: "print(1)", request_id: uuid() }, { id: "5" }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(502);
  const passedUpdate = db.mock.calls.find((call) => String(call[0]).includes("UPDATE plan_tasks SET state = $1")
    && String(call[0]).includes("current_submission_id"));
  expect(passedUpdate).toBeUndefined();
});

it("scopes coach reads to the authenticated owner", async () => {
  db.mockResolvedValueOnce([]);
  const res = response();
  await handler("/api/journey/tasks/:id/chat")(request({ message: "giúp mình", request_id: uuid() }, { id: "5" }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(404);
  expect(db.mock.calls[0][1]).toEqual([5, 7]);
});

it("cannot cancel another user's run", async () => {
  db.mockResolvedValueOnce([]);
  const res = response();
  await handler("/api/journey/runs/:id/cancel")(request({}, { id: "22" }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(404);
  expect(db.mock.calls[0][1]).toEqual([22, 7]);
});

it("renders the journey page with labelled states and no plan state", async () => {
  const res = response();
  await handler("/journey")({ user: { id: 7 }, query: {} } as never, res as never, vi.fn());
  expect(res.setHeader).toHaveBeenCalledWith("Cache-Control", "private, no-store");
  const data = res.render.mock.calls[0][1];
  expect(data.statusLabel("passed")).toBe("Đã đạt");
  expect(data.quizVersion).toBe("v2");
  expect(data.quiz).toHaveLength(6);
  expect(data.deploymentQuiz).toHaveLength(6);
  expect(JSON.stringify(data.quiz)).not.toMatch(/correct|answer/);
  expect(typeof data.renderChatMd).toBe("function");
  expect(data.plan).toBeNull();
});

// ── Idempotency and interrupted recovery ────────────────────────────────────

it("replays a stored pass after the task is already passed", async () => {
  db.mockResolvedValueOnce([{ ...taskRow, state: "passed" }]);
  db.mockResolvedValueOnce([{
    id: 11, task_id: 5, status: "evaluated", content: "print(1)", language: "python",
    evaluation: passedEvaluation,
  }]);
  const res = response();
  await handler("/api/journey/tasks/:id/submit")(
    request({ content: "print(1)", language: "python", request_id: uuid() }, { id: "5" }) as never,
    res as never, vi.fn(),
  );
  expect(res.json).toHaveBeenCalledWith({
    ok: true, duplicate: true, submission_id: 11, evaluation: passedEvaluation,
  });
  expect(agentEvaluate).not.toHaveBeenCalled();
});

it("rejects a reused request_id with different submission content", async () => {
  db.mockResolvedValueOnce([taskRow]);
  db.mockResolvedValueOnce([{
    id: 11, task_id: 5, status: "evaluated", content: "nội dung khác", language: "python",
    evaluation: passedEvaluation,
  }]);
  const res = response();
  await handler("/api/journey/tasks/:id/submit")(
    request({ content: "print(1)", language: "python", request_id: uuid() }, { id: "5" }) as never,
    res as never, vi.fn(),
  );
  expect(res.status).toHaveBeenCalledWith(409);
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({ error: "idempotency_conflict" }));
  expect(agentEvaluate).not.toHaveBeenCalled();
});

it("lets a learner retry after an interrupted submission with a clear error", async () => {
  db.mockResolvedValueOnce([taskRow]);
  db.mockResolvedValueOnce([{
    id: 11, task_id: 5, status: "failed", content: "print(1)", language: "python", evaluation: null,
  }]);
  const res = response();
  await handler("/api/journey/tasks/:id/submit")(
    request({ content: "print(1)", language: "python", request_id: uuid() }, { id: "5" }) as never,
    res as never, vi.fn(),
  );
  expect(res.status).toHaveBeenCalledWith(409);
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({
    error: "submission_interrupted", retryable: true,
  }));
});

it("does not create a second submission for concurrent duplicate requests", async () => {
  let submissionLookups = 0;
  db.mockImplementation(async (sql: string) => {
    const text = String(sql);
    if (text.includes("FROM plan_tasks t")) return [taskRow];
    if (text.includes("FROM task_submissions") && text.includes("idempotency_key")) {
      submissionLookups += 1;
      return submissionLookups === 1 ? [] : [{
        id: 11, task_id: 5, status: "evaluating", content: "print(1)", language: "python",
        evaluation: null,
      }];
    }
    if (text.includes("FROM agent_runs WHERE user_id")) return [];
    if (text.includes("SELECT state FROM plan_tasks WHERE id = $1 FOR UPDATE")) {
      return [{ state: "submitted" }];
    }
    return [];
  });
  const res = response();
  await handler("/api/journey/tasks/:id/submit")(
    request({ content: "print(1)", language: "python", request_id: uuid() }, { id: "5" }) as never,
    res as never, vi.fn(),
  );
  expect(res.status).toHaveBeenCalledWith(409);
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({ error: "submission_in_progress" }));
  expect(db.mock.calls.some((call) => String(call[0]).includes("INSERT INTO task_submissions"))).toBe(false);
});

it("replays a stored coach answer for the same request and payload", async () => {
  db.mockResolvedValueOnce([taskRow]);
  const digest = digestOf({ v: 2, task_id: 5, message: "giúp mình", hint_level: 0 });
  db.mockResolvedValueOnce([{
    id: 22, kind: "coach", status: "succeeded", task_id: 5, result: coachResult,
    input_digest: digest,
  }]);
  const res = response();
  await handler("/api/journey/tasks/:id/chat")(
    request({ message: "giúp mình", hint_level: 0, request_id: uuid() }, { id: "5" }) as never,
    res as never, vi.fn(),
  );
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({
    ok: true, duplicate: true, result: coachResult, answer_html: expect.any(String),
  }));
  expect(agentCoach).not.toHaveBeenCalled();
});

it("rejects a reused coach request_id with a different question", async () => {
  db.mockResolvedValueOnce([taskRow]);
  db.mockResolvedValueOnce([{
    id: 22, kind: "coach", status: "succeeded", task_id: 5, result: coachResult,
    input_digest: digestOf({ v: 2, task_id: 5, message: "câu cũ", hint_level: 0 }),
  }]);
  const res = response();
  await handler("/api/journey/tasks/:id/chat")(
    request({ message: "câu mới", hint_level: 0, request_id: uuid() }, { id: "5" }) as never,
    res as never, vi.fn(),
  );
  expect(res.status).toHaveBeenCalledWith(409);
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({ error: "idempotency_conflict" }));
  expect(agentCoach).not.toHaveBeenCalled();
});

it("asks for a new request_id when the previous start run failed", async () => {
  db.mockResolvedValueOnce([{
    id: 1, kind: "plan", status: "failed", input_digest: startDigest(planInput),
  }]);
  const res = response();
  await handler("/api/journey/start")(
    request({ ...planInput, request_id: uuid() }) as never, res as never, vi.fn(),
  );
  expect(res.status).toHaveBeenCalledWith(409);
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({
    error: "run_failed", retryable: true,
  }));
});

it("answers the pending submit with 409 when its run is cancelled", async () => {
  // The response stays writable, like a client whose submit is still connected
  // while a separate cancel request aborts the run.
  const closeCallbacks: Array<() => void> = [];
  const res = {
    status: vi.fn(), json: vi.fn(), render: vi.fn(), setHeader: vi.fn(),
    once: vi.fn((event: string, cb: () => void) => {
      if (event === "close") closeCallbacks.push(cb);
    }),
    off: vi.fn(), writableEnded: false, headersSent: false, destroyed: false,
  };
  res.status.mockReturnValue(res);

  db.mockImplementation(async (sql: string) => {
    const s = String(sql);
    if (s.includes("p.status = 'active'") && s.includes("FROM plan_tasks t")) return [taskRow];
    if (s.includes("FROM task_submissions") && s.includes("idempotency_key")) return [];
    if (s.includes("FROM agent_runs WHERE user_id = $1 AND request_key")) return [];
    if (s.includes("SELECT state FROM plan_tasks WHERE id = $1 FOR UPDATE")) return [{ state: "in_progress" }];
    if (s.includes("MAX(attempt)")) return [{ attempt: 1 }];
    if (s.includes("INSERT INTO task_submissions")) return [{ id: 11, attempt: 1 }];
    if (s.includes("INSERT INTO agent_runs")) return [{ id: 22 }];
    return [];
  });

  let rejectEval: ((err: Error) => void) | null = null;
  agentEvaluate.mockImplementation((_body: unknown, signal?: AbortSignal) => new Promise((_resolve, reject) => {
    rejectEval = reject;
    signal?.addEventListener("abort", () => {
      const err = new Error("aborted");
      err.name = "AbortError";
      reject(err);
    });
  }) as never);

  const pending = handler("/api/journey/tasks/:id/submit")(
    request({ content: "print(1)", language: "python", request_id: uuid() }, { id: "5" }) as never,
    res as never, vi.fn(),
  ) as Promise<unknown>;
  // Let the handler reach the agent call, then abort like the cancel endpoint.
  for (let i = 0; i < 20 && !rejectEval; i += 1) await new Promise((r) => setImmediate(r));
  expect(rejectEval).not.toBeNull();
  closeCallbacks[0]?.();
  await pending;

  expect(res.status).toHaveBeenCalledWith(409);
  expect(res.json).toHaveBeenCalledWith(expect.objectContaining({ error: "run_cancelled" }));
  expect(db.mock.calls.some((call) => String(call[0]).includes("SET status = 'evaluated'"))).toBe(false);
});

it('routes deployment goals to deployment and grades the DevOps quiz', async () => {
  db.mockReset().mockResolvedValue([]).mockResolvedValueOnce([]).mockResolvedValueOnce([{ id: 101 }]);
  vi.mocked(recommender.agentPlan).mockResolvedValue({ ok: false, error: { code: 'test', message: 'test' }, steps: [] } as never);
  const res = response();
  await handler('/api/journey/start')(request({ ...planInput, goal: 'Tôi muốn thực hành deploy', track: 'devops', project_slug: 'auto', request_id: uuid() }) as never, res as never, vi.fn());
  expect(recommender.agentPlan).toHaveBeenCalledWith(expect.objectContaining({ project_slug: 'deploy-app', quiz_score: 3, level: 'intermediate' }), expect.anything(), '127.0.0.1');
});

it('rejects a Python quiz submitted for a deployment plan before provider or database work', async () => {
  db.mockReset();
  vi.mocked(recommender.agentPlan).mockReset();
  const res = response();
  await handler('/api/journey/start')(request({ ...planInput, goal: 'Deploy my application', project_slug: 'deploy-app', request_id: uuid() }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(400);
  expect(db).not.toHaveBeenCalled();
  expect(recommender.agentPlan).not.toHaveBeenCalled();
});

it('includes explicit project choice in the start digest', () => {
  expect(startDigest({ ...planInput, project_slug: 'deploy-app' })).not.toBe(startDigest({ ...planInput, project_slug: 'expense-api' }));
});

it('grades the versioned project quiz while preserving the normalized agent score contract', async () => {
  db.mockResolvedValue([]).mockResolvedValueOnce([]).mockResolvedValueOnce([{ id: 101 }]);
  vi.mocked(recommender.agentPlan).mockResolvedValue({ ok: false, error: { code: 'test', message: 'test' }, steps: [] } as never);
  await handler('/api/journey/start')(request({
    ...planInput, assessment_version: 'v2', answers: [1, 0, 2, 1, 0, 2], request_id: uuid(),
  }) as never, response() as never, vi.fn());
  expect(recommender.agentPlan).toHaveBeenCalledWith(expect.objectContaining({
    project_slug: 'expense-api', quiz_score: 3, level: 'intermediate',
  }), expect.anything(), '127.0.0.1');
});

it.each([
  { assessment_version: 'v2', answers: [0, 1, 2] },
  { assessment_version: 'v3', answers: [1, 0, 2, 1, 0, 2] },
  { answers: [1, 0, 2, 1, 0, 2] },
])('rejects quiz answers that do not match their declared version: %j', async (input) => {
  const agentPlan = vi.mocked(recommender.agentPlan);
  agentPlan.mockReset();
  const res = response();
  await handler('/api/journey/start')(request({ ...planInput, ...input, request_id: uuid() }) as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(400);
  expect(db).not.toHaveBeenCalled();
  expect(agentPlan).not.toHaveBeenCalled();
});

it('persists the validated deployment project and DevOps profile, preserving the previous plan', async () => {
  db.mockReset().mockImplementation(async (sql) => {
    if (sql.includes('INSERT INTO agent_runs')) return [{ id: 101 }] as never;
    if (sql.includes('COALESCE(MAX(version)')) return [{ version: 2 }] as never;
    if (sql.includes('INSERT INTO learning_plans')) return [{ id: 102 }] as never;
    if (sql.includes('INSERT INTO plan_milestones')) return [{ id: 103 }] as never;
    return [];
  });
  vi.mocked(recommender.agentPlan).mockResolvedValue({ ok: true, steps: [], result: {
    project_slug: 'deploy-app', title: 'Deploy ứng dụng', summary: 'Thực hành triển khai ứng dụng có sẵn',
    assumptions: [], mode: 'rule_based', resource_status: 'unavailable', estimated_weeks: 1, limits: [],
    milestones: [{ position: 1, title: 'Chuẩn bị', outcome: 'Xác định ứng dụng cần triển khai', tasks: [{
      slug: 'deployment-inventory', title: 'Kiểm kê ứng dụng', brief: 'Mô tả ứng dụng sẵn có cần triển khai', deliverable: 'Runbook triển khai',
      criteria: [{ id: 'app-name', label: 'Có tên ứng dụng', kind: 'deployment', target: 'inventory', required: true }],
      evidence_requirements: ['README'], hint_ladder: ['Ghi phiên bản ứng dụng'], resources: [],
    }] }],
  } } as never);
  const res = response();
  await handler('/api/journey/start')(request({ ...planInput, goal: 'Deploy my application', track: 'devops', project_slug: 'deploy-app', request_id: uuid() }) as never, res as never, vi.fn());
  expect(res.json).toHaveBeenCalledWith({ ok: true, plan_id: 102 });
  const planInsert = db.mock.calls.find(([sql]) => sql.includes('INSERT INTO learning_plans'))!;
  expect(planInsert[1]![11]).toBe('deploy-app');
  expect(planInsert[1]![12]).toBe('devops');
  const profileInsert = db.mock.calls.find(([sql]) => sql.includes('INSERT INTO learning_profiles'))!;
  expect(profileInsert[1]!.slice(8)).toEqual(['devops', 'deploy-app']);
  expect(db.mock.calls.some(([sql]) => sql.includes("SET status = 'superseded'"))).toBe(true);
  expect(db.mock.calls.some(([sql]) => /DELETE FROM learning_plans/i.test(sql))).toBe(false);
});

it.each(['deploy-app', 'expense-api', 'unknown', ['deploy-app']])('validates a project deep link: %s', async (project) => {
  const res = response();
  await handler('/journey')({ user: { id: 7 }, query: { new: '1', project } } as never, res as never, vi.fn());
  const data = res.render.mock.calls[0][1];
  expect(data.selectedProject).toBe(typeof project === 'string' && ['deploy-app', 'expense-api'].includes(project) ? project : 'auto');
  expect(data.newPlan).toBe(true);
});
