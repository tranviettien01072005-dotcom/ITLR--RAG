import { z } from "zod";
import { query, withTransaction, type QueryFn } from "../db/pool";

/**
 * Web-side truth for the learning journey. Python returns proposals/analysis;
 * these schemas are the trust boundary before anything is persisted or rendered.
 */

const resourceSchema = z.object({
  item_id: z.number().int().positive().nullable().optional(),
  title: z.string().min(1).max(300),
  url: z.string().max(1000).default(""),
  origin: z.string().max(120).default(""),
  excerpt: z.string().max(1200).default(""),
}).passthrough();

export const criterionSpecSchema = z.object({
  id: z.string().min(2).max(60),
  label: z.string().min(3).max(200),
  kind: z.string().min(3).max(80),
  target: z.string().max(120).default(""),
  required: z.boolean().default(true),
}).passthrough();

const taskSpecSchema = z.object({
  slug: z.string().min(2).max(80),
  title: z.string().min(3).max(200),
  brief: z.string().min(10).max(4000),
  deliverable: z.string().min(5).max(1000),
  estimated_minutes: z.number().int().min(15).max(600).optional(),
  criteria: z.array(criterionSpecSchema).min(1).max(12),
  evidence_requirements: z.array(z.string()).min(1).max(8),
  hint_ladder: z.array(z.string()).min(1).max(4),
  resources: z.array(resourceSchema).max(4).default([]),
}).passthrough();

const milestoneSpecSchema = z.object({
  position: z.number().int().min(1).max(20),
  title: z.string().min(3).max(200),
  outcome: z.string().min(5).max(1000),
  tasks: z.array(taskSpecSchema).min(1).max(6),
}).passthrough();

export const planResultSchema = z.object({
  project_slug: z.enum(["expense-api", "deploy-app"]),
  title: z.string().min(3).max(300),
  summary: z.string().min(5).max(2000),
  assumptions: z.array(z.string()).max(12),
  mode: z.string().min(3).max(80),
  resource_status: z.enum(["ok", "partial", "unavailable", "not_requested"]),
  estimated_weeks: z.number().int().min(1).max(260),
  milestones: z.array(milestoneSpecSchema).min(1).max(20),
  limits: z.array(z.string()).max(12),
}).passthrough();

const evidenceRefSchema = z.object({
  line: z.number().int().positive().nullable().optional(),
  snippet: z.string().max(200).default(""),
  kind: z.string().max(40).default("static"),
}).passthrough();

const criterionResultSchema = z.object({
  id: z.string().min(2).max(60),
  label: z.string().min(3).max(200),
  required: z.boolean(),
  status: z.enum(["pass", "fail", "unknown"]),
  reason: z.string().max(1000),
  evidence: z.array(evidenceRefSchema).max(6).default([]),
}).passthrough();

export const nextStepSchema = z.object({
  kind: z.enum(["revise", "next_task", "complete_plan", "wait"]),
  title: z.string().min(3).max(300),
  detail: z.string().max(1000),
}).passthrough();

export const evaluationResultSchema = z.object({
  outcome: z.enum(["passed", "needs_revision"]),
  summary: z.string().min(3).max(3000),
  criteria: z.array(criterionResultSchema).min(1).max(12),
  execution: z.literal("not_run"),
  runtime_verified: z.literal(false).default(false),
  analysis_mode: z.enum(["static_ast", "pattern", "text"]),
  feedback_mode: z.enum(["llm", "rule_based", "template"]),
  model_note: z.string().max(3000).default(""),
  limits: z.array(z.string()).max(12),
  injection_suspected: z.boolean().default(false),
  next_step: nextStepSchema,
}).passthrough().superRefine((value, ctx) => {
  // Defence in depth: the Web tier never accepts "passed" while a required
  // criterion is fail/unknown, even if the agent claims it.
  if (value.outcome === "passed" && value.criteria.some(c => c.required && c.status !== "pass")) {
    ctx.addIssue({
      code: z.ZodIssueCode.custom,
      message: "outcome=passed nhưng còn tiêu chí bắt buộc chưa đạt",
    });
  }
});

const citationSchema = z.object({
  item_id: z.number().int().positive().nullable().optional(),
  title: z.string().min(1).max(300),
  url: z.string().max(1000).default(""),
  excerpt: z.string().max(1200).default(""),
}).passthrough();

export const coachResultSchema = z.object({
  answer: z.string().min(1).max(12000),
  mode: z.enum(["llm", "template", "refusal"]),
  basis: z.enum(["guidance", "evidence", "task", "static_review"]),
  evidence_status: z.enum(["used", "none", "unavailable"]),
  citations: z.array(citationSchema).max(3).default([]),
  citation_status: z.enum(["valid", "missing", "invalid", "not_applicable"]),
  history_used: z.boolean().default(false),
  limits: z.array(z.string()).max(8),
}).passthrough();

export type PlanResult = z.infer<typeof planResultSchema>;
export type EvaluationResult = z.infer<typeof evaluationResultSchema>;
export type CoachResult = z.infer<typeof coachResultSchema>;
export type CriterionSpec = z.infer<typeof criterionSpecSchema>;

export type TaskState = "locked" | "available" | "in_progress" | "submitted" | "needs_revision" | "passed";
export type RunStatus = "running" | "succeeded" | "failed" | "cancelled" | "timed_out";

export interface ProfileRow {
  track: string;
  goal: string;
  score: number;
  level: "beginner" | "intermediate";
  weekly_minutes: number;
  self_rating: number;
  experience: string;
  project_slug: string;
  updated_at: Date | string;
}

export interface PlanRow {
  id: number;
  user_id: number;
  version: number;
  status: "active" | "superseded" | "completed";
  project_slug: string;
  goal: string;
  level: "beginner" | "intermediate";
  weekly_minutes: number;
  summary: string;
  assumptions: string[];
  agent_mode: string;
  resource_status: string;
  estimated_weeks: number;
  created_at: Date | string;
}

export interface MilestoneRow {
  id: number;
  plan_id: number;
  position: number;
  title: string;
  outcome: string;
  status: "locked" | "active" | "completed";
}

export interface TaskRow {
  id: number;
  plan_id: number;
  milestone_id: number;
  position: number;
  slug: string;
  title: string;
  brief: string;
  deliverable: string;
  estimated_minutes: number;
  acceptance_criteria: CriterionSpec[];
  evidence_requirements: string[];
  hint_ladder: string[];
  resources: z.infer<typeof resourceSchema>[];
  state: TaskState;
  current_submission_id: number | null;
  updated_at: Date | string;
}

export interface SubmissionRow {
  id: number;
  user_id: number;
  task_id: number;
  attempt: number;
  content: string;
  language: string;
  status: "evaluating" | "evaluated" | "failed" | "cancelled";
  evaluation: unknown;
  evaluation_mode: string | null;
  created_at: Date | string;
  evaluated_at: Date | string | null;
}

export interface RunRow {
  id: number;
  user_id: number;
  plan_id: number | null;
  task_id: number | null;
  submission_id: number | null;
  kind: "plan" | "evaluation" | "coach" | "next_step";
  status: RunStatus;
  result: unknown;
  error_code: string;
  started_at: Date | string;
  finished_at: Date | string | null;
}

export interface RunStepRow {
  run_id: number;
  seq: number;
  tool: string;
  status: string;
  duration_ms: number;
  summary: string;
  error_code: string;
}

export interface MessageRow {
  id: number;
  user_id: number;
  task_id: number;
  role: "user" | "assistant";
  content: string;
  metadata: Record<string, unknown>;
  created_at: Date | string;
}

export interface JourneyState {
  profile: ProfileRow | null;
  plan: PlanRow | null;
  milestones: MilestoneRow[];
  tasks: TaskRow[];
  currentTask: TaskRow | null;
  currentMilestone: MilestoneRow | null;
  currentSubmission: SubmissionRow | null;
  submissions: SubmissionRow[];
  evaluation: EvaluationResult | null;
  messages: MessageRow[];
  runs: (RunRow & { steps: RunStepRow[] })[];
  pendingRun: (RunRow & { steps: RunStepRow[] }) | null;
  progress: { passed: number; total: number; percent: number };
  evidence: { task: TaskRow; submission: SubmissionRow; evaluation: EvaluationResult }[];
}

export const LIFECYCLE_LABELS: Record<string, string> = {
  locked: "Chưa mở", available: "Sẵn sàng", in_progress: "Đang làm", submitted: "Đang đánh giá",
  needs_revision: "Cần sửa", passed: "Đã đạt",
  active: "Đang học", completed: "Hoàn tất", superseded: "Đã thay thế",
  running: "Đang xử lý", succeeded: "Hoàn tất", failed: "Thất bại",
  cancelled: "Đã hủy", timed_out: "Quá thời gian",
  plan: "Lập kế hoạch", evaluation: "Đánh giá", coach: "Huấn luyện", next_step: "Bước tiếp theo",
};

export function statusLabel(status: string): string {
  return LIFECYCLE_LABELS[status] || status;
}

export function canSubmit(state: TaskState): boolean {
  return state === "available" || state === "in_progress" || state === "needs_revision";
}

export function nextOpenTask(tasks: TaskRow[]): TaskRow | null {
  return tasks.find((task) => task.state !== "passed" && task.state !== "locked") ||
    tasks.find((task) => task.state !== "passed") || null;
}

export function isLastTask(tasks: TaskRow[], taskId: number): boolean {
  return tasks.length > 0 && tasks[tasks.length - 1].id === taskId;
}

export function taskSpec(row: TaskRow) {
  return {
    slug: row.slug,
    title: row.title,
    brief: row.brief,
    deliverable: row.deliverable,
    estimated_minutes: row.estimated_minutes,
    criteria: row.acceptance_criteria,
    evidence_requirements: row.evidence_requirements,
    hint_ladder: row.hint_ladder,
    resources: row.resources,
  };
}

export function currentEvaluation(submission: SubmissionRow | null): EvaluationResult | null {
  if (!submission || submission.status !== "evaluated" || !submission.evaluation) return null;
  const parsed = evaluationResultSchema.safeParse(submission.evaluation);
  return parsed.success ? parsed.data : null;
}

export function envelopeResult<T>(envelope: { ok: boolean; result: unknown; error: unknown }, schema: z.ZodType<T>):
  { ok: true; data: T } | { ok: false; error: string } {
  if (!envelope.ok || !envelope.result) return { ok: false, error: "Agent không trả về kết quả." };
  const parsed = schema.safeParse(envelope.result);
  if (!parsed.success) return { ok: false, error: "Agent trả về kết quả sai hợp đồng." };
  return { ok: true, data: parsed.data };
}

/** In-memory cancellation handles for runs started by this single Web process. */
const activeRuns = new Map<number, { userId: number; abort: () => void }>();

export function registerRun(runId: number, userId: number, abort: () => void): void {
  activeRuns.set(runId, { userId, abort });
}

export function unregisterRun(runId: number): void {
  activeRuns.delete(runId);
}

export function abortRun(runId: number, userId: number): boolean {
  const entry = activeRuns.get(runId);
  if (!entry || entry.userId !== userId) return false;
  entry.abort();
  activeRuns.delete(runId);
  return true;
}

/**
 * Any `running` row this process is not actively executing is left over from a
 * restart or crash. Recovery is one transaction: the run, its submission and the
 * task go back to a state the learner can act on. It never touches a finished run,
 * a newer evaluating submission, or a task that already holds a result.
 *
 * `processStartedAt` is captured at module load, before this process serves any
 * request. This process can only create runs *after* it, so `started_at` earlier
 * than it identifies a predecessor's orphan immediately on restart. Runs this
 * process created are protected from the insert→register race by that same
 * ordering; the 60s clause only catches ones this process later abandoned.
 */
const processStartedAt = new Date().toISOString();

export async function repairStaleRuns(userId: number): Promise<void> {
  const activeIds = [...activeRuns.entries()]
    .filter(([, entry]) => entry.userId === userId)
    .map(([id]) => id);
  await withTransaction(async (q) => {
    const stale = await q<{ id: number; task_id: number | null; submission_id: number | null }>(
      `UPDATE agent_runs
          SET status = 'failed', error_code = 'interrupted', finished_at = now()
        WHERE user_id = $1 AND status = 'running'
          AND (started_at < $3
               OR (started_at < now() - interval '60 seconds'
                   AND NOT (id = ANY($2::int[]))))
        RETURNING id, task_id, submission_id`,
      [userId, activeIds, processStartedAt],
    );
    if (!stale.length) return;
    const submissionIds = stale.flatMap((run) => run.submission_id ? [run.submission_id] : []);
    if (submissionIds.length) {
      await q(
        `UPDATE task_submissions SET status = 'failed'
          WHERE id = ANY($1::int[]) AND status = 'evaluating'`,
        [submissionIds],
      );
    }
    const taskIds = [...new Set(stale.flatMap((run) => run.task_id ? [run.task_id] : []))];
    if (!taskIds.length) return;
    // Only revert a task whose interrupted submission is still the active one.
    // A newer `evaluating` submission keeps the task in `submitted`. The
    // `current_submission_id` may still point at an older needs_revision result,
    // so it must not gate recovery.
    await q(
      `UPDATE plan_tasks t SET state = 'in_progress', updated_at = now()
        WHERE t.id = ANY($1::int[]) AND t.state = 'submitted'
          AND NOT EXISTS (
            SELECT 1 FROM task_submissions s
             WHERE s.task_id = t.id AND s.status = 'evaluating')`,
      [taskIds],
    );
  });
}

async function runSteps(runIds: number[]): Promise<Map<number, RunStepRow[]>> {
  const map = new Map<number, RunStepRow[]>();
  if (!runIds.length) return map;
  const rows = await query<RunStepRow>(
    `SELECT run_id, seq, tool, status, duration_ms, summary, error_code
       FROM agent_run_steps WHERE run_id = ANY($1::int[]) ORDER BY run_id, seq`,
    [runIds],
  );
  for (const row of rows) {
    const list = map.get(row.run_id) || [];
    list.push(row);
    map.set(row.run_id, list);
  }
  return map;
}

export async function loadJourneyState(userId: number, q: QueryFn = query): Promise<JourneyState> {
  await repairStaleRuns(userId);
  const [profileRow] = await q<ProfileRow>(
    `SELECT track, goal, score, level, weekly_minutes, self_rating, experience,
            project_slug, updated_at
       FROM learning_profiles WHERE user_id = $1`,
    [userId],
  );
  const [plan] = await q<PlanRow>(
    `SELECT * FROM learning_plans WHERE user_id = $1 AND status = 'active'`,
    [userId],
  );
  if (!plan) {
    return {
      profile: profileRow || null, plan: null, milestones: [], tasks: [], currentTask: null,
      currentMilestone: null, currentSubmission: null, submissions: [], evaluation: null,
      messages: [], runs: [], pendingRun: null,
      progress: { passed: 0, total: 0, percent: 0 }, evidence: [],
    };
  }
  const [milestones, tasks, submissions, runs] = await Promise.all([
    q<MilestoneRow>("SELECT * FROM plan_milestones WHERE plan_id = $1 ORDER BY position", [plan.id]),
    q<TaskRow>("SELECT * FROM plan_tasks WHERE plan_id = $1 ORDER BY position", [plan.id]),
    q<SubmissionRow>(
      `SELECT s.* FROM task_submissions s JOIN plan_tasks t ON t.id = s.task_id
        WHERE s.user_id = $1 AND t.plan_id = $2 ORDER BY s.id DESC LIMIT 60`,
      [userId, plan.id],
    ),
    q<RunRow>(
      `SELECT id, user_id, plan_id, task_id, submission_id, kind, status, result,
              error_code, started_at, finished_at
         FROM agent_runs WHERE user_id = $1 ORDER BY id DESC LIMIT 20`,
      [userId],
    ),
  ]);
  const steps = await runSteps(runs.map((run) => run.id));
  const runsWithSteps = runs.map((run) => ({ ...run, steps: steps.get(run.id) || [] }));
  const currentTask = nextOpenTask(tasks);
  const currentMilestone = currentTask
    ? milestones.find((m) => m.id === currentTask.milestone_id) || null
    : null;
  const currentSubmission = currentTask
    ? submissions.find((s) => s.task_id === currentTask.id) || null
    : null;
  const messages = currentTask
    ? await q<MessageRow>(
      "SELECT * FROM task_messages WHERE user_id = $1 AND task_id = $2 ORDER BY id DESC LIMIT 30",
      [userId, currentTask.id],
    ).then((rows) => rows.reverse())
    : [];
  // History is paginated independently of the evidence retained by a passed task.
  const passedTasks = tasks.filter(task => task.state === "passed");
  const missing = passedTasks.filter(task =>
    !submissions.some(s => s.task_id === task.id && (task.current_submission_id === null
      ? s.status === "evaluated" : s.id === task.current_submission_id)));
  const retained = missing.length ? await q<SubmissionRow>(`
    SELECT s.* FROM plan_tasks t
    JOIN LATERAL (
      SELECT s.* FROM task_submissions s
      WHERE s.task_id=t.id AND s.user_id=$1 AND s.status='evaluated'
        AND (t.current_submission_id IS NULL OR s.id=t.current_submission_id)
      ORDER BY s.id DESC LIMIT 1
    ) s ON true WHERE t.plan_id=$2 AND t.id=ANY($3::int[])`,
    [userId, plan.id, missing.map(t => t.id)],
  ) : [];
  const evidenceRows = [...submissions, ...retained];
  const evaluation = currentEvaluation(currentSubmission);
  const passed = passedTasks.length;
  const evidence = passedTasks
    .map((task) => {
      const submission = evidenceRows.find(s => s.task_id === task.id && (task.current_submission_id === null
        ? s.status === "evaluated" : s.id === task.current_submission_id));
      const evalResult = currentEvaluation(submission || null);
      return submission && evalResult ? { task, submission, evaluation: evalResult } : null;
    })
    .filter((item): item is { task: TaskRow; submission: SubmissionRow; evaluation: EvaluationResult } => Boolean(item));
  return {
    profile: profileRow || null,
    plan,
    milestones,
    tasks,
    currentTask,
    currentMilestone,
    currentSubmission,
    submissions,
    evaluation,
    messages,
    runs: runsWithSteps,
    pendingRun: runsWithSteps.find((run) => run.status === "running") || null,
    progress: { passed, total: tasks.length, percent: tasks.length ? Math.round(passed * 100 / tasks.length) : 0 },
    evidence,
  };
}
