import { Router } from "express";
import { query } from "../db/pool";
import { requireAuth } from "../middleware/auth";
import { recommender, RecItem, DEFAULT_SEARCH_MIN_PCT } from "../services/recommender";
import { renderChatMd, storedChatSchema, safeSourceUrl, ChatSource } from "../services/chat-stream";
import { fetchPosts } from "../services/posts";
import { LessonRow } from "../db/types";

const LEVELS = ["Cơ bản", "Trung cấp", "Nâng cao"];

export const pagesRouter = Router();

interface Course {
  item_id: number;
  title: string;
  type: string;
  level: string | null;
  description: string;
  category: string;
  topics: string;
  instructor: string;
  platform: string;
  link: string;
}

async function savedIdSet(userId?: number): Promise<Set<number>> {
  if (!userId) return new Set<number>();
  const rows = await query<{ course_id: number }>(
    "SELECT course_id FROM enrollments WHERE user_id = $1",
    [userId],
  );
  return new Set(rows.map((r) => r.course_id));
}

pagesRouter.get("/", async (_req, res) => {
  const categories = await query<{ category: string; n: number }>(
    "SELECT category, count(*)::int AS n FROM courses WHERE category IS NOT NULL GROUP BY category ORDER BY n DESC LIMIT 8",
  );
  let prompts: string[] = [];
  try {
    prompts = (await recommender.suggested()).prompts;
  } catch (err) {
    console.warn("[pages] suggested prompts unavailable:", (err as Error).message);
  }
  res.render("home", { title: "Nền tảng học tập CNTT", categories, prompts });
});

pagesRouter.get("/search", async (req, res) => {
  const q = (req.query.q as string | undefined)?.trim() || "";
  const type = (req.query.type as string | undefined) || "";
  const level = ((req.query.level as string | undefined) || "").normalize("NFC");
  let minPct = parseInt((req.query.min_pct as string) || String(DEFAULT_SEARCH_MIN_PCT), 10);
  if (Number.isNaN(minPct)) minPct = DEFAULT_SEARCH_MIN_PCT;
  minPct = Math.min(100, Math.max(0, minPct));
  const savedIds = await savedIdSet(req.user?.id);
  const base = { q, type, level, levels: LEVELS, minPct, savedIds };
  if (!q) {
    return res.render("search", { title: "Tìm kiếm", data: null, recError: false, ...base });
  }
  try {
    const data = await recommender.search(q, type || null, minPct, req.ip);
    if (level)
      data.results = data.results.filter((r) => (r.level || "").normalize("NFC") === level);
    res.render("search", { title: `Tìm: ${q}`, data, recError: false, ...base });
  } catch {
    res.render("search", { title: `Tìm: ${q}`, data: null, recError: true, ...base });
  }
});

pagesRouter.get("/courses/:id", async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id))
    return res.status(404).render("error", { title: "404", message: "Khóa học không tồn tại." });

  const rows = await query<Course>("SELECT * FROM courses WHERE item_id = $1", [id]);
  const course = rows[0];
  if (!course)
    return res
      .status(404)
      .render("error", { title: "404", message: "Không tìm thấy khóa học này." });

  // Crawled catalog links are untrusted; drop non-HTTP(S) schemes before they reach href.
  course.link = safeSourceUrl(course.link);

  let related: RecItem[] = [];
  try {
    related = (await recommender.search(course.title, null, 88, req.ip)).results
      .filter((r) => r.item_id !== id)
      .slice(0, 4);
  } catch (err) {
    console.warn("[pages] related courses unavailable:", (err as Error).message);
  }

  let enrollment: { status: string; progress: number } | null = null;
  if (req.user) {
    const er = await query<{ status: string; progress: number }>(
      "SELECT status, progress FROM enrollments WHERE user_id = $1 AND course_id = $2",
      [req.user.id, id],
    );
    enrollment = er[0] || null;
  }
  const savedIds = await savedIdSet(req.user?.id);
  const attachments = await query(
    `SELECT id, filename, mime, size,
            (extracted_text IS NOT NULL AND extracted_text <> '') AS has_text
       FROM attachments WHERE course_id = $1 AND approved ORDER BY id DESC`,
    [id],
  );
  const lessons = await query<LessonRow>(
    `SELECT l.id, l.title, l.youtube_id, l.added_by,
            EXISTS(SELECT 1 FROM lesson_progress lp WHERE lp.lesson_id = l.id AND lp.user_id = $2) AS done
       FROM lessons l WHERE l.course_id = $1 AND l.approved ORDER BY l.id`,
    [id, req.user?.id ?? 0],
  );
  res.render("course", {
    title: course.title,
    course,
    related,
    enrollment,
    savedIds,
    attachments,
    lessons,
  });
});

pagesRouter.get("/dashboard", requireAuth, async (req, res) => {
  const userId = req.user!.id;
  let recError = false;
  // Optional decoration gets a short independent budget; saved courses remain available.
  const recController = new AbortController();
  const recTimer = setTimeout(() => recController.abort(), 2_000);
  const [saved, personas] = await Promise.all([
    query<Course & { status: string; progress: number }>(
      `SELECT c.*, e.status, e.progress
         FROM enrollments e JOIN courses c ON c.item_id = e.course_id
        WHERE e.user_id = $1
        ORDER BY e.updated_at DESC`,
      [userId],
    ),
    recommender.personas(recController.signal, req.ip).catch(() => null),
  ]);
  let forYou: RecItem[] = [];
  if (personas?.length) {
    try {
      const interested = saved.map((c) => c.item_id);
      forYou = (await recommender.forYou(personas[0].uid, interested, recController.signal, req.ip)).recs.slice(0, 8);
    } catch {
      recError = true;
    }
  } else {
    recError = true;
  }
  clearTimeout(recTimer);
  const savedIds = new Set(saved.map((c) => c.item_id));
  res.render("dashboard", { title: "Bảng điều khiển", saved, forYou, recError, savedIds });
});

pagesRouter.get("/blog", requireAuth, async (req, res) => {
  const posts = await fetchPosts(req.user!.id);
  res.render("blog", { title: "Cộng đồng IT", posts });
});

pagesRouter.get("/blog/:id", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id))
    return res.status(404).render("error", { title: "404", message: "Bài viết không hợp lệ." });
  const posts = await fetchPosts(req.user!.id, undefined, id);
  if (!posts.length)
    return res
      .status(404)
      .render("error", { title: "404", message: "Bài viết không tồn tại hoặc đã bị xóa." });
  res.render("blog", { title: "Bài viết cộng đồng", posts, single: true });
});

pagesRouter.get("/chat", requireAuth, async (req, res) => {
  const uid = req.user!.id;
  let prompts: string[] = [];
  try {
    prompts = (await recommender.suggested()).prompts;
  } catch (err) {
    console.warn("[pages] chat prompts unavailable:", (err as Error).message);
  }

  const conversations = await query(
    "SELECT id, title, updated_at FROM conversations WHERE user_id = $1 ORDER BY updated_at DESC LIMIT 50",
    [uid],
  );

  let messages: { role: string; html: string | null; content: string; sources: (ChatSource & { safe_url: string })[] }[] = [];
  let activeId: number | null = null;
  const c = parseInt(req.query.c as string, 10);
  if (!Number.isNaN(c)) {
    const own = await query("SELECT 1 FROM conversations WHERE id = $1 AND user_id = $2", [c, uid]);
    if (own.length) {
      activeId = c;
      const rows = await query<{ role: string; content: string; metadata: unknown }>(
        "SELECT role, content, metadata FROM messages WHERE conversation_id = $1 ORDER BY id DESC LIMIT 200",
        [c],
      );
      messages = rows.reverse().map((m) => {
        const metadata = storedChatSchema.safeParse(m.metadata);
        const sources = metadata.success ? metadata.data.sources : [];
        return {
          role: m.role, content: m.content,
          html: m.role === "assistant" ? renderChatMd(m.content, sources) : null,
          sources: sources.map(source => ({ ...source, safe_url: safeSourceUrl(source.url || source.link) })),
        };
      });
    }
  }
  res.render("chat", { title: "Trợ lý CNTT", prompts, conversations, messages, activeId });
});
