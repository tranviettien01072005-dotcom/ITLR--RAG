import crypto from "node:crypto";
import { Router, type Request, type Response } from "express";
import { z } from "zod";
import { query, withTransaction, type QueryFn } from "../db/pool";
import { requireAuth } from "../middleware/auth";
import { assess } from "../services/learning";
import { assessDiagnostic, publicDiagnostic } from "../services/learning-assessment";
import { AgentHttpError, recommender, type AgentStep } from "../services/recommender";
import { safeSourceUrl, renderChatMd } from "../services/chat-stream";
import {
  abortRun,
  canSubmit,
  coachResultSchema,
  envelopeResult,
  evaluationResultSchema,
  loadJourneyState,
  planResultSchema,
  registerRun,
  taskSpec,
  unregisterRun,
  statusLabel,
  type CoachResult,
  type TaskRow,
  type TaskState,
} from "../services/journey";

export const journeyRouter = Router();

const uuid = z.string().uuid();
const startFields = {
  goal: z.string().trim().min(5).max(240),
  weekly_minutes: z.number().int().min(60).max(2400),
  self_rating: z.number().int().min(0).max(2),
  experience: z.string().trim().max(500).default(""),
  track: z.enum(["python", "devops"]).default("python"),
  project_slug: z.enum(["auto", "expense-api", "deploy-app"]).optional(),
  request_id: uuid,
};
const startSchema = z.union([
  z.strictObject({
    ...startFields,
    answers: z.array(z.number().int().min(0).max(2)).length(3),
  }),
  z.strictObject({
    ...startFields,
    assessment_version: z.literal("v2"),
    answers: z.array(z.number().int().min(0).max(3)).length(6),
  }),
]);

const submitSchema = z.object({
  content: z.string().min(1).max(50_000),
  language: z.enum(["python", "javascript", "typescript", "text"]).default("python"),
  request_id: uuid,
}).strict();

const chatSchema = z.object({
  message: z.string().trim().min(1).max(2000),
  hint_level: z.number().int().min(0).max(3).default(0),
  request_id: uuid,
}).strict();

type RunKind = "plan" | "evaluation" | "coach" | "next_step";

interface TaskContextRow extends TaskRow {
  goal: string;
  level: "beginner" | "intermediate";
  plan_id: number;
  plan_status: string;
  milestone_position: number;
}

/** Abort work when the HTTP client goes away; never leave a run "running" forever. */
function control(req: Request, res: Response) {
  const controller = new AbortController();
  const abort = () => {
    if (!res.writableEnded && !controller.signal.aborted) controller.abort();
  };
  req.once("aborted", abort);
  res.once("close", abort);
  return {
    signal: controller.signal,
    abort,
    cleanup: () => {
      req.off("aborted", abort);
      res.off("close", abort);
    },
  };
}

function agentError(res: Response, err: unknown, fallback: string) {
  if (res.headersSent) return;
  if (err instanceof AgentHttpError) {
    res.status(err.status).json({
      error: err.code, message: err.message, retryable: err.retryable, steps: err.steps,
    });
    return;
  }
  if (err instanceof Error && err.name === "AbortError") {
    res.status(499).json({ error: "client_aborted", message: "Yêu cầu đã bị hủy." });
    return;
  }
  res.status(502).json({ error: "agent_unavailable", message: fallback, retryable: true });
}

/**
 * Answer the original request when its run was aborted by the cancel endpoint.
 * The client is still connected, so returning silently would leave the submit
 * fetch hanging forever. If the abort came from a client disconnect the socket
 * is already gone, so only write when the response is still usable.
 */
function replyRunCancelled(res: Response): void {
  if (res.headersSent || res.writableEnded || res.destroyed) return;
  res.status(409).json({
    error: "run_cancelled", message: "Tác vụ đã bị hủy; kết quả không được lưu.",
  });
}

async function saveSteps(q: QueryFn, runId: number, steps: AgentStep[]) {
  for (const step of steps) {
    await q(
      `INSERT INTO agent_run_steps (run_id, seq, tool, status, duration_ms, summary, error_code)
       VALUES ($1,$2,$3,$4,$5,$6,$7) ON CONFLICT (run_id, seq) DO NOTHING`,
      [runId, step.seq, step.tool, step.status, step.duration_ms, step.summary, step.error_code],
    );
  }
}

async function finishRun(q: QueryFn, runId: number, status: string, errorCode: string,
                         result: unknown | null, steps: AgentStep[]) {
  await q(
    `UPDATE agent_runs SET status = $1, error_code = $2, result = $3, finished_at = now()
      WHERE id = $4`,
    [status, errorCode, result === null ? null : JSON.stringify(result), runId],
  );
  await saveSteps(q, runId, steps);
}

export const digestOf = (value: unknown) =>
  crypto.createHash("sha256").update(JSON.stringify(value)).digest("hex");

type ReplayDecision =
  | { kind: "none" }
  | { kind: "replay"; body: Record<string, unknown> }
  | { kind: "busy"; error: string; message: string; retryable?: boolean }
  | { kind: "conflict"; message: string };

/** Send a replay/conflict/busy decision. Returns true when the response is done. */
function replyReplay(res: Response, decision: ReplayDecision): boolean {
  if (decision.kind === "none") return false;
  if (decision.kind === "replay") {
    res.json(decision.body);
    return true;
  }
  if (decision.kind === "conflict") {
    res.status(409).json({ error: "idempotency_conflict", message: decision.message });
    return true;
  }
  res.status(409).json({
    error: decision.error, message: decision.message, retryable: Boolean(decision.retryable),
  });
  return true;
}

interface PlanReplayRow {
  id: number;
  kind: RunKind;
  status: string;
  input_digest: string;
}

/** A start request is replayed only for the same canonical input, never silently. */
async function planReplay(userId: number, requestId: string, digest: string): Promise<ReplayDecision> {
  const [run] = await query<PlanReplayRow>(
    "SELECT id, kind, status, input_digest FROM agent_runs WHERE user_id = $1 AND request_key = $2",
    [userId, requestId]);
  if (!run) return { kind: "none" };
  if (run.kind !== "plan") {
    return { kind: "conflict", message: "request_id đã được dùng cho tác vụ khác." };
  }
  if (run.input_digest !== digest) {
    return { kind: "conflict", message: "request_id đã được dùng với mục tiêu/đầu vào khác." };
  }
  if (run.status === "succeeded") {
    const [plan] = await query<{ id: number }>(
      "SELECT id FROM learning_plans WHERE user_id = $1 AND request_key = $2",
      [userId, requestId]);
    if (!plan) {
      return { kind: "conflict",
        message: "Lần chạy trước đã xong nhưng không tìm thấy kế hoạch; hãy tạo yêu cầu mới." };
    }
    return { kind: "replay", body: { ok: true, duplicate: true, plan_id: plan.id } };
  }
  if (run.status === "running") {
    return { kind: "busy", error: "run_in_progress", message: "Yêu cầu này đang được xử lý." };
  }
  return { kind: "busy", error: "run_failed", retryable: true,
    message: "Yêu cầu trước đã lỗi hoặc bị hủy; hãy tạo yêu cầu mới." };
}

export const startDigest = (input: {
  goal: string; weekly_minutes: number; self_rating: number; experience: string;
  answers: number[]; track: string; project_slug?: "auto" | "expense-api" | "deploy-app";
  assessment_version?: "v2";
}) => digestOf({ v: 2, ...input });

interface SubmissionReplayRow {
  id: number;
  task_id: number;
  status: string;
  content: string;
  language: string;
  evaluation: unknown;
}

/**
 * Replay/conflict decision for submissions. It runs *before* task-state checks,
 * so a successful retry whose response was lost still returns the stored result
 * even though the task is now `passed`.
 */
async function submissionReplay(
  userId: number, taskId: number, requestId: string, content: string, language: string,
): Promise<ReplayDecision> {
  const [existing] = await query<SubmissionReplayRow>(
    `SELECT id, task_id, status, content, language, evaluation
       FROM task_submissions WHERE user_id = $1 AND idempotency_key = $2`,
    [userId, requestId]);
  if (!existing) {
    const [run] = await query<{ id: number; kind: RunKind }>(
      "SELECT id, kind FROM agent_runs WHERE user_id = $1 AND request_key = $2",
      [userId, requestId]);
    if (run) {
      return { kind: "conflict", message: "request_id đã được dùng cho tác vụ khác." };
    }
    return { kind: "none" };
  }
  if (existing.task_id !== taskId) {
    return { kind: "conflict", message: "request_id đã được dùng cho nhiệm vụ khác." };
  }
  if (existing.content !== content || existing.language !== language) {
    return { kind: "conflict", message: "request_id đã được dùng với nội dung bài nộp khác." };
  }
  if (existing.status === "evaluated") {
    const parsed = evaluationResultSchema.safeParse(existing.evaluation);
    if (!parsed.success) {
      return { kind: "conflict",
        message: "Kết quả đã lưu không hợp lệ; hãy nộp lại với request_id mới." };
    }
    return { kind: "replay", body: {
      ok: true, duplicate: true, submission_id: existing.id, evaluation: parsed.data,
    } };
  }
  if (existing.status === "evaluating") {
    return { kind: "busy", error: "submission_in_progress",
      message: "Bài nộp này đang được xử lý. Hãy chờ hoặc hủy tác vụ." };
  }
  return { kind: "busy", error: "submission_interrupted", retryable: true,
    message: existing.status === "cancelled"
      ? "Lần nộp trước đã bị hủy; hãy nộp lại với request_id mới."
      : "Lần nộp trước bị gián đoạn; hãy nộp lại với request_id mới." };
}

interface CoachReplayRow {
  id: number;
  kind: RunKind;
  status: string;
  task_id: number | null;
  result: unknown;
  input_digest: string;
}

async function coachReplay(
  userId: number, taskId: number, requestId: string, digest: string,
): Promise<ReplayDecision> {
  const [run] = await query<CoachReplayRow>(
    `SELECT id, kind, status, task_id, result, input_digest
       FROM agent_runs WHERE user_id = $1 AND request_key = $2`,
    [userId, requestId]);
  if (!run) return { kind: "none" };
  if (run.kind !== "coach") {
    return { kind: "conflict", message: "request_id đã được dùng cho tác vụ khác." };
  }
  if (run.task_id !== taskId) {
    return { kind: "conflict", message: "request_id đã được dùng cho nhiệm vụ khác." };
  }
  if (run.input_digest !== digest) {
    return { kind: "conflict", message: "request_id đã được dùng với câu hỏi khác." };
  }
  if (run.status === "succeeded") {
    const parsed = coachResultSchema.safeParse(run.result);
    if (!parsed.success) {
      return { kind: "conflict",
        message: "Câu trả lời đã lưu không hợp lệ; hãy hỏi lại với request_id mới." };
    }
    return { kind: "replay", body: {
      ok: true, duplicate: true, result: parsed.data, answer_html: renderCoachHtml(parsed.data),
    } };
  }
  if (run.status === "running") {
    return { kind: "busy", error: "run_in_progress", message: "Tin nhắn này đang được xử lý." };
  }
  return { kind: "busy", error: "run_failed", retryable: true,
    message: "Lượt hỏi trước đã lỗi hoặc bị hủy; hãy hỏi lại với request_id mới." };
}

async function taskForUser(taskId: number, userId: number) {
  const [row] = await query<TaskContextRow>(
    `SELECT t.*, p.goal, p.level, p.id AS plan_id, p.status AS plan_status,
            m.position AS milestone_position
       FROM plan_tasks t
       JOIN learning_plans p ON p.id = t.plan_id
       JOIN plan_milestones m ON m.id = t.milestone_id
      WHERE t.id = $1 AND p.user_id = $2 AND p.status = 'active'`,
    [taskId, userId],
  );
  return row || null;
}

async function isLastTaskInPlan(planId: number, taskId: number): Promise<boolean> {
  const [row] = await query<{ last_id: number | null }>(
    "SELECT max(id) AS last_id FROM plan_tasks WHERE plan_id = $1",
    [planId],
  );
  return Boolean(row?.last_id) && row.last_id === taskId;
}

function wireTask<T extends TaskRow>(row: T): T {
  return {
    ...row,
    acceptance_criteria: Array.isArray(row.acceptance_criteria) ? row.acceptance_criteria : [],
    evidence_requirements: Array.isArray(row.evidence_requirements) ? row.evidence_requirements : [],
    hint_ladder: Array.isArray(row.hint_ladder) ? row.hint_ladder : [],
    resources: Array.isArray(row.resources) ? row.resources : [],
  };
}

journeyRouter.get("/journey", requireAuth, async (req, res) => {
  const state = await loadJourneyState(req.user!.id);
  const isbnTask = state.tasks.find(task => task.slug === "http-errors" && task.state === "passed");
  const isbnPassed = isbnTask ? (await query<{ id: number }>(
    `SELECT id FROM task_messages WHERE user_id = $1 AND task_id = $2
      AND role = 'assistant' AND metadata @> '{"kind":"isbn_transfer_v1","passed":true}'::jsonb LIMIT 1`,
    [req.user!.id, isbnTask.id],
  )).length > 0 : false;
  res.setHeader("Cache-Control", "private, no-store");
  res.render("journey", {
    title: "Dự án thực hành",
    ...state,
    isbnTask,
    isbnPassed,
    statusLabel,
    quiz: publicDiagnostic("python").questions,
    deploymentQuiz: publicDiagnostic("devops").questions,
    quizVersion: "v2",
    selectedProject: req.query.project === "deploy-app" || req.query.project === "expense-api" ? req.query.project : "auto",
    newPlan: req.query.new === "1",
    notice: typeof req.query.notice === "string" ? req.query.notice.slice(0, 200) : "",
    renderChatMd,
  });
});

journeyRouter.post("/api/journey/tasks/:id/isbn", requireAuth, async (req, res) => {
  const taskId = z.coerce.number().int().positive().max(2147483647).safeParse(req.params.id);
  const attempt = z.object({
    match: z.enum(["second", "404"]),
    missing: z.enum(["404", "422"]),
  }).strict().safeParse(req.body);
  if (!taskId.success || !attempt.success) {
    return res.status(400).json({ error: "Chọn kết quả cho cả hai trường hợp." });
  }
  const userId = req.user!.id;
  const passed = attempt.data.match === "second" && attempt.data.missing === "404";
  const result = await withTransaction(async q => {
    const [task] = await q<{ id: number }>(
      `SELECT t.id FROM plan_tasks t JOIN learning_plans p ON t.plan_id = p.id
        WHERE t.id = $1 AND p.user_id = $2 AND p.status = 'active'
        AND t.slug = 'http-errors' AND t.state = 'passed' FOR UPDATE OF t`,
      [taskId.data, userId],
    );
    if (!task) return false;
    const metadata = JSON.stringify({ kind: "isbn_transfer_v1", ...attempt.data, passed });
    await q(
      `INSERT INTO task_messages (user_id, task_id, role, content, metadata)
       SELECT $1,$2,'assistant',$3,$4::jsonb
       WHERE NOT EXISTS (SELECT 1 FROM task_messages WHERE user_id = $1 AND task_id = $2
         AND role = 'assistant' AND metadata = $4::jsonb)`,
      [userId, task.id, passed ? "Đạt bài áp dụng ISBN (trắc nghiệm)." : "Cần thử lại bài áp dụng ISBN.", metadata],
    );
    return true;
  });
  if (!result) return res.status(404).json({ error: "Bài áp dụng chưa mở hoặc không thuộc kế hoạch của bạn." });
  return res.json({ ok: true, passed });
});

journeyRouter.post("/api/journey/start", requireAuth, async (req, res) => {
  const parsed = startSchema.safeParse(req.body);
  if (!parsed.success) {
    return res.status(400).json({ error: "Thông tin mục tiêu chưa hợp lệ (mục tiêu 5–240 ký tự, 60–2400 phút/tuần)." });
  }
  const userId = req.user!.id;
  const { goal, weekly_minutes, self_rating, experience, answers, track, request_id, project_slug } = parsed.data;
  const normalizedGoal = goal.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const selectedProject = project_slug && project_slug !== "auto" ? project_slug
    : /\bdeploy(?:ment)?\b|trien khai|\bdocker\b|\bdevops\b/.test(normalizedGoal) ? "deploy-app" : "expense-api";
  const expectedTrack = selectedProject === "deploy-app" ? "devops" : "python";
  if (track !== expectedTrack) {
    return res.status(400).json({ error: "quiz_track_mismatch", message: "Hãy trả lời bộ câu hỏi đúng với dự án đã chọn." });
  }
  const assessmentVersion = "assessment_version" in parsed.data ? parsed.data.assessment_version : undefined;
  const result = assessmentVersion === "v2" ? assessDiagnostic(track, answers) : assess(track, answers);
  const digest = startDigest({ goal, weekly_minutes, self_rating, experience, answers, track,
    ...(project_slug === undefined ? {} : { project_slug }),
    ...(assessmentVersion ? { assessment_version: assessmentVersion } : {}) });

  const replay = await planReplay(userId, request_id, digest);
  if (replyReplay(res, replay)) return;

  const [run] = await query<{ id: number }>(
    `INSERT INTO agent_runs (user_id, kind, status, request_key, input_digest)
     VALUES ($1, 'plan', 'running', $2, $3)
     ON CONFLICT (user_id, request_key) DO NOTHING RETURNING id`,
    [userId, request_id, digest],
  );
  if (!run) {
    const raced = await planReplay(userId, request_id, digest);
    if (replyReplay(res, raced)) return;
    return res.status(409).json({ error: "run_in_progress", message: "Yêu cầu trùng đang được xử lý." });
  }

  const ctl = control(req, res);
  registerRun(run.id, userId, ctl.abort);

  try {
    const envelope = await recommender.agentPlan<unknown>({
      project_slug: selectedProject,
      goal,
      level: result.level,
      quiz_score: result.score,
      self_rating,
      weekly_minutes,
      experience,
    }, ctl.signal, req.ip);

    if (ctl.signal.aborted) {
      await withTransaction((q) => finishRun(q, run.id, "cancelled", "client_aborted", null, []));
      return;
    }
    const validated = envelopeResult(envelope, planResultSchema);
    if (!validated.ok) {
      await withTransaction((q) => finishRun(q, run.id, "failed", "invalid_result", null, envelope.steps));
      return res.status(502).json({ error: "invalid_result", message: validated.error });
    }
    const plan = validated.data;
    if (plan.project_slug !== selectedProject) {
      await withTransaction((q) => finishRun(q, run.id, "failed", "project_mismatch", null, envelope.steps));
      return res.status(502).json({ error: "project_mismatch", message: "Kế hoạch trả về không khớp dự án đã chọn." });
    }
    const planId = await withTransaction(async (q) => {
      await q("SELECT id FROM users WHERE id = $1 FOR UPDATE", [userId]);
      const [again] = await q<{ id: number }>(
        "SELECT id FROM learning_plans WHERE user_id = $1 AND request_key = $2", [userId, request_id]);
      if (again) return again.id;
      await q(
        `UPDATE learning_plans SET status = 'superseded', superseded_at = now()
          WHERE user_id = $1 AND status = 'active'`, [userId]);
      const [versionRow] = await q<{ version: number }>(
        "SELECT COALESCE(MAX(version), 0) + 1 AS version FROM learning_plans WHERE user_id = $1", [userId]);
      const [created] = await q<{ id: number }>(
        `INSERT INTO learning_plans
           (user_id, version, status, project_slug, goal, level, weekly_minutes, summary,
            assumptions, agent_mode, resource_status, estimated_weeks, request_key, track)
         VALUES ($1,$2,'active',$12,$3,$4,$5,$6,$7,$8,$9,$10,$11,$13)
         RETURNING id`,
        [userId, versionRow.version, goal, result.level, weekly_minutes, plan.summary,
         JSON.stringify(plan.assumptions), plan.mode, plan.resource_status,
         plan.estimated_weeks, request_id, plan.project_slug, expectedTrack]);
      let taskPosition = 0;
      for (const [mi, milestone] of plan.milestones.entries()) {
        const [m] = await q<{ id: number }>(
          `INSERT INTO plan_milestones (plan_id, position, title, outcome, status)
           VALUES ($1,$2,$3,$4,$5) RETURNING id`,
          [created.id, milestone.position, milestone.title, milestone.outcome,
           mi === 0 ? "active" : "locked"]);
        for (const [ti, task] of milestone.tasks.entries()) {
          taskPosition += 1;
          await q(
            `INSERT INTO plan_tasks
               (plan_id, milestone_id, position, slug, title, brief, deliverable,
                estimated_minutes, acceptance_criteria, evidence_requirements, hint_ladder,
                resources, state)
             VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)`,
            [created.id, m.id, taskPosition, task.slug, task.title, task.brief, task.deliverable,
             task.estimated_minutes || (result.level === "beginner" ? 90 : 60),
             JSON.stringify(task.criteria), JSON.stringify(task.evidence_requirements),
             JSON.stringify(task.hint_ladder), JSON.stringify(task.resources),
             mi === 0 && ti === 0 ? "available" : "locked"]);
        }
      }
      // The versioned diagnostic owns the entire roadmap profile, including
      // the track used to interpret its answers. Keep it intact on conflict.
      await q(
        `INSERT INTO learning_profiles
           (user_id, track, goal, score, level, weekly_minutes, self_rating, experience,
            project_slug, survey, updated_at)
         VALUES ($1,$9,$2,$3,$4,$5,$6,$7,$10,$8,now())
         ON CONFLICT (user_id) DO UPDATE SET
           track = EXCLUDED.track, goal = EXCLUDED.goal, score = EXCLUDED.score,
           level = EXCLUDED.level, weekly_minutes = EXCLUDED.weekly_minutes,
           self_rating = EXCLUDED.self_rating, experience = EXCLUDED.experience,
           project_slug = EXCLUDED.project_slug, survey = EXCLUDED.survey,
           updated_at = now()
         WHERE learning_profiles.survey->>'assessment_version' IS NULL`,
        [userId, goal, result.score, result.level, weekly_minutes, self_rating, experience,
         JSON.stringify({ assessment_version: assessmentVersion, answers, source: "self_reported+rule_based" }),
         expectedTrack, plan.project_slug]);
      await finishRun(q, run.id, "succeeded", "", plan, envelope.steps);
      await q("UPDATE agent_runs SET plan_id = $1 WHERE id = $2", [created.id, run.id]);
      return created.id;
    });
    return res.json({ ok: true, plan_id: planId });
  } catch (err) {
    const cancelled = ctl.signal.aborted;
    await withTransaction((q) => finishRun(q, run.id, cancelled ? "cancelled" : "failed",
      cancelled ? "client_aborted" : (err instanceof AgentHttpError ? err.code : "agent_unavailable"),
      null, err instanceof AgentHttpError ? err.steps : [])).catch(() => {});
    if (cancelled) {
      replyRunCancelled(res);
      return;
    }
    agentError(res, err, "Không tạo được kế hoạch. Kế hoạch cũ (nếu có) được giữ nguyên.");
  } finally {
    ctl.cleanup();
    unregisterRun(run.id);
  }
});

journeyRouter.post("/api/journey/tasks/:id/submit", requireAuth, async (req, res) => {
  const taskId = Number.parseInt(req.params.id, 10);
  if (!Number.isSafeInteger(taskId) || taskId <= 0) {
    return res.status(400).json({ error: "Nhiệm vụ không hợp lệ." });
  }
  const parsed = submitSchema.safeParse(req.body);
  if (!parsed.success) return res.status(400).json({ error: "Bài nộp không hợp lệ (tối đa 50.000 ký tự)." });
  const userId = req.user!.id;

  const taskRow = await taskForUser(taskId, userId);
  if (!taskRow) return res.status(404).json({ error: "Không tìm thấy nhiệm vụ thuộc kế hoạch của bạn." });
  const task = wireTask(taskRow);

  // Idempotency is checked before task state: a lost response for a successful
  // submission must replay even though the task has since become `passed`.
  const replay = await submissionReplay(userId, taskId, parsed.data.request_id,
    parsed.data.content, parsed.data.language);
  if (replyReplay(res, replay)) return;

  if (task.state === "passed") {
    return res.status(409).json({ error: "task_passed", message: "Nhiệm vụ đã đạt; không thể nộp lại." });
  }
  if (task.state === "locked") {
    return res.status(409).json({ error: "task_locked", message: "Nhiệm vụ chưa mở." });
  }
  if (!canSubmit(task.state)) {
    return res.status(409).json({ error: "task_busy", message: "Nhiệm vụ đang được đánh giá. Hãy chờ hoặc hủy tác vụ." });
  }

  type SubmissionCreation =
    | { kind: "blocked" }
    | { kind: "limit" }
    | { kind: "ok"; submission: { id: number; attempt: number }; run: { id: number } };
  let created: SubmissionCreation;
  try {
    created = await withTransaction(async (q) => {
      const [locked] = await q<{ state: TaskState }>(
        "SELECT state FROM plan_tasks WHERE id = $1 FOR UPDATE", [taskId]);
      if (!locked || !canSubmit(locked.state)) return { kind: "blocked" as const };
      const [attemptRow] = await q<{ attempt: number }>(
        "SELECT COALESCE(MAX(attempt), 0) + 1 AS attempt FROM task_submissions WHERE task_id = $1",
        [taskId]);
      if (attemptRow.attempt > 50) return { kind: "limit" as const };
      const [submission] = await q<{ id: number; attempt: number }>(
        `INSERT INTO task_submissions
           (user_id, task_id, attempt, idempotency_key, content, language, status)
         VALUES ($1,$2,$3,$4,$5,$6,'evaluating') RETURNING id, attempt`,
        [userId, taskId, attemptRow.attempt, parsed.data.request_id, parsed.data.content, parsed.data.language]);
      const [run] = await q<{ id: number }>(
        `INSERT INTO agent_runs
           (user_id, plan_id, task_id, submission_id, kind, status, request_key, input_digest)
         VALUES ($1,$2,$3,$4,'evaluation','running',$5,$6) RETURNING id`,
        [userId, task.plan_id, taskId, submission.id, parsed.data.request_id,
         crypto.createHash("sha256").update(parsed.data.content).digest("hex")]);
      await q("UPDATE plan_tasks SET state = 'submitted', updated_at = now() WHERE id = $1", [taskId]);
      return { kind: "ok" as const, submission, run };
    });
  } catch (err) {
    if ((err as { code?: string }).code === "23505") {
      const raced = await submissionReplay(userId, taskId, parsed.data.request_id,
        parsed.data.content, parsed.data.language);
      if (replyReplay(res, raced)) return;
      return res.status(409).json({
        error: "idempotency_conflict", message: "request_id đang được dùng bởi yêu cầu khác.",
      });
    }
    throw err;
  }
  if (created.kind === "limit") {
    return res.status(409).json({
      error: "attempt_limit",
      message: "Nhiệm vụ đã đạt giới hạn 50 lần nộp. Hãy trao đổi với người hướng dẫn.",
    });
  }
  if (created.kind === "blocked") {
    const raced = await submissionReplay(userId, taskId, parsed.data.request_id,
      parsed.data.content, parsed.data.language);
    if (replyReplay(res, raced)) return;
    return res.status(409).json({ error: "task_busy", message: "Nhiệm vụ vừa đổi trạng thái. Hãy tải lại trang." });
  }

  const ctl = control(req, res);
  registerRun(created.run.id, userId, ctl.abort);
  const revert = async (status: "failed" | "cancelled", errorCode: string, steps: AgentStep[]) => {
    await withTransaction(async (q) => {
      await finishRun(q, created.run.id, status, errorCode, null, steps);
      await q("UPDATE task_submissions SET status = $1 WHERE id = $2", [status, created.submission.id]);
      await q(
        "UPDATE plan_tasks SET state = 'in_progress', updated_at = now() WHERE id = $1 AND state = 'submitted'",
        [taskId]);
    });
  };

  try {
    const envelope = await recommender.agentEvaluate<unknown>({
      goal: task.goal,
      level: task.level,
      task: taskSpec(task),
      content: parsed.data.content,
      language: parsed.data.language,
      attempt: created.submission.attempt,
      is_last_task: await isLastTaskInPlan(task.plan_id, taskId),
    }, ctl.signal, req.ip);

    if (ctl.signal.aborted) {
      await revert("cancelled", "client_aborted", []);
      return;
    }
    const validated = envelopeResult(envelope, evaluationResultSchema);
    if (!validated.ok) {
      await revert("failed", "invalid_result", envelope.steps);
      return res.status(502).json({ error: "invalid_result", message: validated.error });
    }
    const evaluation = validated.data;
    const final = await withTransaction(async (q) => {
      const [run] = await q<{ status: string }>(
        "SELECT status FROM agent_runs WHERE id = $1 FOR UPDATE", [created.run.id]);
      if (!run || run.status !== "running") return { ok: false as const, error: "cancelled" };
      const [taskLock] = await q<{ state: string }>(
        "SELECT state FROM plan_tasks WHERE id = $1 FOR UPDATE", [taskId]);
      if (!taskLock) return { ok: false as const, error: "missing" };
      if (taskLock.state === "passed") return { ok: false as const, error: "already_passed" };
      await q(
        `UPDATE task_submissions SET status = 'evaluated', evaluation = $1,
                evaluation_mode = $2, evaluated_at = now() WHERE id = $3`,
        [JSON.stringify(evaluation), evaluation.feedback_mode, created.submission.id]);
      await q(
        `UPDATE plan_tasks SET state = $1, current_submission_id = $2, updated_at = now()
          WHERE id = $3`,
        [evaluation.outcome === "passed" ? "passed" : "needs_revision",
         created.submission.id, taskId]);
      if (evaluation.outcome === "passed") {
        const [counts] = await q<{ total: number; passed: number }>(
          `SELECT count(*)::int AS total, count(*) FILTER (WHERE state = 'passed')::int AS passed
             FROM plan_tasks WHERE milestone_id = $1`, [task.milestone_id]);
        if (counts && counts.passed === counts.total) {
          await q("UPDATE plan_milestones SET status = 'completed' WHERE id = $1", [task.milestone_id]);
        }
        // Open the next task in plan order. Tasks inside a milestone are sequential,
        // so a milestone only completes once every task in it has passed.
        const [nextTask] = await q<{ id: number; milestone_id: number }>(
          `SELECT id, milestone_id FROM plan_tasks
            WHERE plan_id = $1 AND position > $2 ORDER BY position LIMIT 1`,
          [task.plan_id, task.position]);
        if (nextTask) {
          if (nextTask.milestone_id !== task.milestone_id) {
            await q(
              "UPDATE plan_milestones SET status = 'active' WHERE id = $1 AND status = 'locked'",
              [nextTask.milestone_id]);
          }
          await q(
            "UPDATE plan_tasks SET state = 'available', updated_at = now() WHERE id = $1 AND state = 'locked'",
            [nextTask.id]);
        } else {
          await q(
            "UPDATE learning_plans SET status = 'completed' WHERE id = $1 AND status = 'active'",
            [task.plan_id]);
        }
      }
      await finishRun(q, created.run.id, "succeeded", "", evaluation, envelope.steps);
      return { ok: true as const, evaluation };
    });
    if (!final.ok) {
      if (final.error === "already_passed") return res.status(409).json({ error: "task_passed" });
      return res.status(409).json({ error: "run_cancelled", message: "Tác vụ đã bị hủy; kết quả không được lưu." });
    }
    return res.json({ ok: true, evaluation: final.evaluation });
  } catch (err) {
    const cancelled = ctl.signal.aborted;
    await revert(cancelled ? "cancelled" : "failed",
      cancelled ? "client_aborted" : (err instanceof AgentHttpError ? err.code : "agent_unavailable"),
      err instanceof AgentHttpError ? err.steps : []).catch(() => {});
    if (cancelled) {
      replyRunCancelled(res);
      return;
    }
    agentError(res, err, "Không đánh giá được bài nộp. Không có kết quả đạt nào được ghi.");
  } finally {
    ctl.cleanup();
    unregisterRun(created.run.id);
  }
});

journeyRouter.post("/api/journey/tasks/:id/chat", requireAuth, async (req, res) => {
  const taskId = Number.parseInt(req.params.id, 10);
  if (!Number.isSafeInteger(taskId) || taskId <= 0) {
    return res.status(400).json({ error: "Nhiệm vụ không hợp lệ." });
  }
  const parsed = chatSchema.safeParse(req.body);
  if (!parsed.success) return res.status(400).json({ error: "Tin nhắn không hợp lệ (tối đa 2.000 ký tự)." });
  const userId = req.user!.id;
  const taskRow = await taskForUser(taskId, userId);
  if (!taskRow) return res.status(404).json({ error: "Không tìm thấy nhiệm vụ thuộc kế hoạch của bạn." });
  const task = wireTask(taskRow);
  const digest = digestOf({
    v: 2, task_id: taskId, message: parsed.data.message, hint_level: parsed.data.hint_level,
  });

  const replay = await coachReplay(userId, taskId, parsed.data.request_id, digest);
  if (replyReplay(res, replay)) return;

  const [submission] = await query<{ content: string; evaluation: unknown; status: string }>(
    `SELECT content, evaluation, status FROM task_submissions
      WHERE task_id = $1 AND user_id = $2 ORDER BY id DESC LIMIT 1`, [taskId, userId]);
  const history = (await query<{ role: string; content: string }>(
    `SELECT role, content FROM task_messages WHERE user_id = $1 AND task_id = $2
      ORDER BY id DESC LIMIT 8`, [userId, taskId])).reverse();

  const created = await withTransaction(async (q) => {
    const [run] = await q<{ id: number }>(
      `INSERT INTO agent_runs (user_id, plan_id, task_id, kind, status, request_key, input_digest)
       VALUES ($1,$2,$3,'coach','running',$4,$5)
       ON CONFLICT (user_id, request_key) DO NOTHING RETURNING id`,
      [userId, task.plan_id, taskId, parsed.data.request_id, digest]);
    if (!run) return null;
    await q(
      "INSERT INTO task_messages (user_id, task_id, role, content) VALUES ($1,$2,'user',$3)",
      [userId, taskId, parsed.data.message]);
    return run;
  });
  if (!created) {
    const raced = await coachReplay(userId, taskId, parsed.data.request_id, digest);
    if (replyReplay(res, raced)) return;
    return res.status(409).json({ error: "run_in_progress", message: "Tin nhắn trùng đang được xử lý." });
  }

  const ctl = control(req, res);
  registerRun(created.id, userId, ctl.abort);

  try {
    const envelope = await recommender.agentCoach<unknown>({
      goal: task.goal,
      level: task.level,
      task: taskSpec(task),
      message: parsed.data.message,
      submission_excerpt: submission?.content?.slice(0, 6000) || "",
      last_evaluation: submission?.status === "evaluated" ? submission.evaluation : null,
      history,
      hint_level: parsed.data.hint_level,
    }, ctl.signal, req.ip);

    if (ctl.signal.aborted) {
      await withTransaction((q) => finishRun(q, created.id, "cancelled", "client_aborted", null, []));
      return;
    }
    const validated = envelopeResult(envelope, coachResultSchema);
    if (!validated.ok) {
      await withTransaction((q) => finishRun(q, created.id, "failed", "invalid_result", null, envelope.steps));
      return res.status(502).json({ error: "invalid_result", message: validated.error });
    }
    const result = validated.data;
    const metadata = {
      mode: result.mode, basis: result.basis, evidence_status: result.evidence_status,
      citation_status: result.citation_status, limits: result.limits,
      citations: result.citations.map((c) => ({ ...c, url: safeSourceUrl(c.url) })),
    };
    const saved = await withTransaction(async (q) => {
      const [run] = await q<{ status: string }>(
        "SELECT status FROM agent_runs WHERE id = $1 FOR UPDATE", [created.id]);
      if (!run || run.status !== "running") return null;
      const [message] = await q<{ id: number }>(
        `INSERT INTO task_messages (user_id, task_id, role, content, metadata)
         VALUES ($1,$2,'assistant',$3,$4) RETURNING id`,
        [userId, taskId, result.answer, JSON.stringify(metadata)]);
      await finishRun(q, created.id, "succeeded", "", result, envelope.steps);
      return { message_id: message.id, result, metadata };
    });
    if (!saved) {
      return res.status(409).json({ error: "run_cancelled", message: "Tác vụ đã bị hủy; câu trả lời không được lưu." });
    }
    return res.json({ ok: true, ...saved, answer_html: renderCoachHtml(result) });
  } catch (err) {
    const cancelled = ctl.signal.aborted;
    await withTransaction((q) => finishRun(q, created.id, cancelled ? "cancelled" : "failed",
      cancelled ? "client_aborted" : (err instanceof AgentHttpError ? err.code : "agent_unavailable"),
      null, err instanceof AgentHttpError ? err.steps : [])).catch(() => {});
    if (cancelled) {
      replyRunCancelled(res);
      return;
    }
    agentError(res, err, "Không nhận được phản hồi từ huấn luyện viên. Tin nhắn của bạn vẫn được giữ.");
  } finally {
    ctl.cleanup();
    unregisterRun(created.id);
  }
});

function renderCoachHtml(result: CoachResult): string {
  return renderChatMd(result.answer, result.citations.map((c) => ({ item_id: c.item_id || 0 })));
}

journeyRouter.post("/api/journey/runs/:id/cancel", requireAuth, async (req, res) => {
  const runId = Number.parseInt(req.params.id, 10);
  if (!Number.isSafeInteger(runId) || runId <= 0) {
    return res.status(400).json({ error: "Tác vụ không hợp lệ." });
  }
  const userId = req.user!.id;
  const [run] = await query<{
    id: number; status: string; task_id: number | null; submission_id: number | null;
  }>(
    "SELECT id, status, task_id, submission_id FROM agent_runs WHERE id = $1 AND user_id = $2",
    [runId, userId]);
  if (!run) return res.status(404).json({ error: "Không tìm thấy tác vụ." });
  if (run.status !== "running") return res.json({ ok: true, already: true });
  abortRun(runId, userId);
  const cancelled = await withTransaction(async (q) => {
    const [locked] = await q<{ status: string }>(
      "SELECT status FROM agent_runs WHERE id = $1 FOR UPDATE", [runId]);
    if (!locked || locked.status !== "running") return false;
    await q(
      "UPDATE agent_runs SET status = 'cancelled', error_code = 'user_cancelled', finished_at = now() WHERE id = $1",
      [runId]);
    if (run.submission_id) {
      await q("UPDATE task_submissions SET status = 'cancelled' WHERE id = $1 AND status = 'evaluating'",
        [run.submission_id]);
      await q(
        "UPDATE plan_tasks SET state = 'in_progress', updated_at = now() WHERE id = $1 AND state = 'submitted'",
        [run.task_id]);
    }
    return true;
  });
  return res.json({ ok: true, cancelled });
});
