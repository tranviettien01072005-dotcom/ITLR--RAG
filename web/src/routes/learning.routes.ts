import { Router } from "express";
import { z } from "zod";
import { assessDiagnostic, publicDiagnostic } from "../services/learning-assessment";
import { query } from "../db/pool";
import { requireAuth } from "../middleware/auth";
import { assess, buildRoadmap, diagnosticSchema, loadRoadmapResources, progressSchema, tracks, Track, trackSchema } from "../services/learning";
import { saveCourseProgress, withCourseProgress } from "../services/lesson-progress";

export const learningRouter = Router();
type Profile = { track: Track; goal: string; score: number; level: string; updated_at: string; weekly_minutes?: number; survey?: { assessment_version?: string; answers?: unknown } };
const v2Schema = z.object({ track: trackSchema, goal: z.string().trim().min(5).max(240), assessment_version: z.literal("v2"), answers: z.array(z.number().int().min(0).max(3)).length(6), weekly_minutes: z.number().int().min(60).max(2400).default(300) }).strict();

function savedAssessment(profile: Profile | null) {
  if (profile?.survey?.assessment_version !== "v2") return null;
  try { return assessDiagnostic(profile.track, profile.survey.answers); } catch { return null; }
}

learningRouter.get("/learning", requireAuth, async (req, res) => {
  const [profile] = await query<Profile>("SELECT track, goal, score, level, updated_at, weekly_minutes, survey FROM learning_profiles WHERE user_id = $1", [req.user!.id]);
  const parsed = trackSchema.safeParse(req.query.track);
  const track = parsed.success ? parsed.data : profile?.track || "python";
  const activeProfile = profile?.track === track ? profile : null;
  const assessment = savedAssessment(activeProfile);
  const roadmap = activeProfile ? buildRoadmap(track, activeProfile.level, await loadRoadmapResources(query, req.user!.id, track), { goal: activeProfile.goal, weeklyMinutes: activeProfile.weekly_minutes, assessment: assessment || undefined }) : [];
  res.setHeader("Cache-Control", "private, no-store");
  res.render("learning", { title: "Lộ trình học", profile: activeProfile, track, tracks, quiz: publicDiagnostic(track).questions, quizVersion: "v2", assessment, roadmap });
});

learningRouter.post("/api/learning/diagnostic", requireAuth, async (req, res) => {
  if (req.body?.assessment_version !== undefined) {
    const parsedV2 = v2Schema.safeParse(req.body);
    if (!parsedV2.success) return res.status(400).json({ error: "Chọn mục tiêu và trả lời đủ 6 câu hỏi của bộ hiện tại; thời gian 60–2400 phút/tuần." });
    const { track, goal, answers, weekly_minutes } = parsedV2.data;
    const result = assessDiagnostic(track, answers);
    await query(`INSERT INTO learning_profiles (user_id, track, goal, score, level, weekly_minutes, survey)
      VALUES ($1,$2,$3,$4,$5,$6,$7) ON CONFLICT (user_id) DO UPDATE SET
      track=EXCLUDED.track, goal=EXCLUDED.goal, score=EXCLUDED.score, level=EXCLUDED.level,
      weekly_minutes=EXCLUDED.weekly_minutes, survey=EXCLUDED.survey, updated_at=now()`,
      [req.user!.id, track, goal, result.score, result.level, weekly_minutes,
       JSON.stringify({assessment_version:"v2", answers, source:"self_reported+rule_based"})]);
    const { review, ...summary } = result;
    return res.json({
      ok: true, ...summary,
      review: review.map(({ question_id, prompt, selected, correct, explanation }) => ({
        question_id, prompt, selected, is_correct: selected === correct, explanation,
      })),
    });
  }
  const parsed = diagnosticSchema.safeParse(req.body);
  if (!parsed.success) return res.status(400).json({ error: "Chọn mục tiêu và trả lời đủ 3 câu hỏi (mục tiêu 5–240 ký tự)." });
  const { track, goal, answers } = parsed.data;
  const result = assess(track, answers);
  await query(
    `INSERT INTO learning_profiles (user_id, track, goal, score, level)
     VALUES ($1,$2,$3,$4,$5) ON CONFLICT (user_id)
     DO UPDATE SET track = EXCLUDED.track, goal = EXCLUDED.goal, score = EXCLUDED.score,
       level = EXCLUDED.level, survey = '{}'::jsonb, updated_at = now()`, [req.user!.id, track, goal, result.score, result.level]);
  res.json({ ok: true, ...result });
});

learningRouter.post("/api/learning/progress", requireAuth, async (req, res) => {
  const parsed = progressSchema.safeParse(req.body);
  if (!parsed.success) return res.status(400).json({ error: "Tiến độ không hợp lệ: đã lưu = 0%, hoàn thành = 100%." });
  const { course_id, status, progress } = parsed.data;
  // The current roadmap is computed server-side so a client cannot save an unrelated or synthetic item here.
  const [profile] = await query<Profile>("SELECT track, level FROM learning_profiles WHERE user_id = $1", [req.user!.id]);
  if (!profile) return res.status(409).json({ error: "Hãy hoàn thành đánh giá đầu vào trước." });
  const allowed = buildRoadmap(profile.track, profile.level, await loadRoadmapResources(query, req.user!.id, profile.track)).some(s => s.resources.some(r => r.item_id === course_id));
  if (!allowed) return res.status(404).json({ error: "Tài nguyên không thuộc lộ trình hiện tại." });
  const enrollment = await withCourseProgress(course_id, q => saveCourseProgress(req.user!.id, course_id, { status, progress }, q));
  res.json({ ok: true, enrollment });
});
