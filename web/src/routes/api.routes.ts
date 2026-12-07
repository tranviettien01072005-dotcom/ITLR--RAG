import { handleChat, handleChatStream } from "./chat.handlers";
import { validateUploads } from "../middleware/uploads";
import { Router, Request, Response, NextFunction } from "express";
import multer from "multer";
import { z } from "zod";
import { query, withTransaction } from "../db/pool";
import { recomputeLessonProgress, saveCourseProgress, syncCourseEnrollments, withCourseProgress } from "../services/lesson-progress";
import { canModerate, handleOperatorRevocation, lockOperator, recordAdminAction } from "../services/admin-audit";
import { requireAuth } from "../middleware/auth";
import { extractText } from "../services/dataset";
import { queuePublication, submissionDigest, submitOnce } from "../services/catalog-publication";
import { addClient, broadcast, sendToUser, isOnline } from "../services/realtime";
import { acceptedFriendIds } from "../services/social";
import { sendVideo } from "../services/http-range";
import { IMAGE_EXTENSIONS, PDF_EXTENSIONS, uploadExtension, uploadName } from "../services/upload-files";

export const apiRouter = Router();

apiRouter.get("/realtime", requireAuth, async (req, res) => {
  const uid = req.user!.id;
  const expiresAt = req.authExpiresAt;
  if (expiresAt === undefined || expiresAt <= Date.now()) return res.status(401).json({ error: "Phiên đã hết hạn." });
  const wasOnline = isOnline(uid);
  let remove: () => void = () => {};
  try {
    // Register while holding a user-row read lock. Password revocation/account deletion
    // waits for this transaction, then closes the registered socket via revokeUser().
    const valid = await withTransaction(async q => {
      const [row] = await q<{ token_version: number }>("SELECT token_version FROM users WHERE id = $1 FOR SHARE", [uid]);
      if (!row || row.token_version !== (req.user!.token_version ?? 0)) return false;
      remove = addClient(uid, res, expiresAt);
      return true;
    });
    if (!valid) return res.status(401).json({ error: "Phiên không còn hiệu lực." });
    if (res.destroyed || res.writableEnded) { remove(); return; }
  } catch (error) { remove(); throw error; }
  res.status(200).set({
    "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-cache, no-transform",
    Connection: "keep-alive",
    "X-Accel-Buffering": "no",
  });
  res.flushHeaders();
  res.write("retry: 5000\n\n");
  res.write('event: ready\ndata: {"ok":true}\n\n');

  const ping = setInterval(() => {
    if (res.destroyed || res.writableEnded) { clearInterval(ping); return; }
    try { res.write(": ping\n\n"); } catch { remove(); res.end(); }
  }, 25000);
  res.once("close", async () => {
    clearInterval(ping);
    remove();
    if (!isOnline(uid)) {
      try {
        await query("UPDATE users SET last_seen = now() WHERE id = $1", [uid]);
        const friends = await acceptedFriendIds(uid);
        const at = new Date().toISOString();
        friends.forEach((fid) => sendToUser(fid, "presence", { user: uid, online: false, last_seen: at }));
      } catch {  }
    }
  });

  try {
    const friends = await acceptedFriendIds(uid);
    if (res.destroyed) return;
    if (!wasOnline) {
      await query("UPDATE users SET last_seen = now() WHERE id = $1", [uid]);
      if (res.destroyed) return;
      friends.forEach((fid) => sendToUser(fid, "presence", { user: uid, online: true }));
    }
    const online = friends.filter((fid) => isOnline(fid));
    res.write(`event: presence_snapshot\ndata: ${JSON.stringify({ online })}\n\n`);
  } catch {  }
});

apiRouter.post("/chat", requireAuth, handleChat);
apiRouter.post("/chat/stream", requireAuth, handleChatStream);

apiRouter.get("/conversations", requireAuth, async (req, res) => {
  const rows = await query(
    "SELECT id, title, updated_at FROM conversations WHERE user_id = $1 ORDER BY updated_at DESC LIMIT 50",
    [req.user!.id]
  );
  res.json(rows);
});

apiRouter.delete("/conversations/:id", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(400).json({ error: "ID không hợp lệ." });
  await query("DELETE FROM conversations WHERE id = $1 AND user_id = $2", [id, req.user!.id]);
  res.json({ ok: true });
});

const saveSchema = z.object({
  course_id: z.coerce.number().int().positive().max(2147483647),
  status: z.enum(["saved", "in_progress", "completed"]).optional(),
  progress: z.coerce.number().int().min(0).max(100).optional(),
}).refine(({ status, progress }) => progress === undefined || status === undefined ||
  (status === "saved" ? progress === 0 : status === "completed" ? progress === 100 : progress > 0 && progress < 100));

apiRouter.post("/save", requireAuth, async (req, res) => {
  const parsed = saveSchema.safeParse(req.body);
  if (!parsed.success) return res.status(400).json({ error: "Dữ liệu không hợp lệ." });
  const { course_id, status, progress } = parsed.data;

  const exists = await query("SELECT 1 FROM courses_available WHERE item_id = $1", [course_id]);
  if (!exists.length) return res.status(404).json({ error: "Khóa học không tồn tại." });

  const pct = progress ?? (status === "completed" ? 100 : status === "in_progress" ? 1 : 0);
  const requested = status === undefined && progress === undefined ? {} : {
    status: status ?? (pct === 0 ? "saved" : pct === 100 ? "completed" : "in_progress"), progress: pct,
  };
  const enrollment = await withCourseProgress(course_id, q => saveCourseProgress(req.user!.id, course_id, requested, q));
  res.json({ ok: true, enrollment });
});

apiRouter.post("/unsave", requireAuth, async (req, res) => {
  const id = parseInt(req.body?.course_id, 10);
  if (Number.isNaN(id)) return res.status(400).json({ error: "Thiếu course_id." });
  await withCourseProgress(id, q => q("DELETE FROM enrollments WHERE user_id = $1 AND course_id = $2", [req.user!.id, id]));
  res.json({ ok: true });
});

const upload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: 10 * 1024 * 1024, files: 1, fields: 20, parts: 22 },
  fileFilter: (_req, file, cb) => cb(null, PDF_EXTENSIONS.has(uploadExtension(file.originalname))),
});

apiRouter.post("/courses/:id/attachments", requireAuth, upload.single("file"), validateUploads, async (req, res) => {
  const courseId = parseInt(req.params.id, 10);
  if (Number.isNaN(courseId)) return res.status(400).json({ error: "Khóa học không hợp lệ." });
  if (!req.file) return res.status(400).json({ error: "Chỉ nhận file PDF (≤ 10MB)." });

  const exists = await query("SELECT 1 FROM courses_available WHERE item_id = $1", [courseId]);
  if (!exists.length) return res.status(404).json({ error: "Khóa học không tồn tại." });

  const original = uploadName(req.file.originalname);
  const text = await extractText(req.file.buffer, uploadExtension(original));
  const approved = canModerate(req);
  const file = req.file;
  const user = req.user!;
  const key = req.get("Idempotency-Key");
  const submission = await submitOnce(`attachment:${courseId}:${user.id}`, key, key ? submissionDigest("", file) : "", async q => {
    if (approved) await lockOperator(q, req);
    const inserted = await q<{ id: number }>(
      `INSERT INTO attachments (course_id, user_id, filename, mime, size, data, extracted_text, approved)
         VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING id, filename, mime, size, created_at`,
      [courseId, user.id, original, file.mimetype, file.size, file.buffer, text || null, approved],
    );
    if (approved) await queuePublication(q, `community:attachment:${inserted[0].id}`, {
      title: original, description: text || original, instructor: user.name, platform: `Khóa học #${courseId}`,
    });
    if (approved) await recordAdminAction(q, req, "attachment.create_approved", inserted[0].id, true);
    return inserted[0];
  });
  if (submission.conflict) return res.status(409).json({ error: "Idempotency key không hợp lệ hoặc đã dùng cho nội dung khác." });
  if (!approved) return res.json({ ok: true, pending: true });
  res.json({ ok: true, attachment: submission.result });
});

apiRouter.delete("/attachments/:id", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(400).json({ error: "ID không hợp lệ." });
  const rows = await query<{ user_id: number }>("SELECT user_id FROM attachments WHERE id = $1", [id]);
  const a = rows[0];
  if (!a) return res.status(404).json({ error: "Không tìm thấy file." });
  const own = a.user_id === req.user!.id;
  if (!own && !canModerate(req))
    return res.status(403).json({ error: "Không có quyền xóa file này." });
  const deleted = own
    ? await query("DELETE FROM attachments WHERE id = $1 AND user_id = $2 RETURNING id", [id, req.user!.id])
    : await withTransaction(async q => {
      await lockOperator(q, req);
      const removed = await q("DELETE FROM attachments WHERE id = $1 RETURNING id", [id]);
      if (removed.length) await recordAdminAction(q, req, "attachment.delete", id, true);
      return removed;
    });
  if (!deleted.length) return res.status(404).json({ error: "Không tìm thấy file." });
  res.json({ ok: true });
});

apiRouter.get("/download/:id", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(404).send("Not found");
  const rows = await query<{ filename: string; mime: string | null; data: Buffer }>(
    "SELECT filename, mime, data FROM attachments WHERE id = $1 AND (approved OR user_id = $2)", [id, req.user!.id]
  );
  const a = rows[0];
  if (!a) return res.status(404).send("Not found");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Content-Type", a.mime || "application/octet-stream");
  res.setHeader("Content-Disposition", `attachment; filename*=UTF-8''${encodeURIComponent(a.filename)}`);
  res.send(a.data);
});

apiRouter.get("/attachment/:id/inline", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(404).send("Not found");
  const rows = await query<{ filename: string; mime: string | null; data: Buffer }>(
    "SELECT filename, mime, data FROM attachments WHERE id = $1 AND (approved OR user_id = $2)", [id, req.user!.id]
  );
  const a = rows[0];
  if (!a) return res.status(404).send("Not found");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Content-Type", a.mime || "application/octet-stream");
  res.setHeader("Content-Disposition", `inline; filename*=UTF-8''${encodeURIComponent(a.filename)}`);
  res.send(a.data);
});

apiRouter.get("/attachment/:id/text", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(404).json({ error: "Not found" });
  const rows = await query<{ extracted_text: string | null; filename: string }>(
    "SELECT extracted_text, filename FROM attachments WHERE id = $1 AND (approved OR user_id = $2)", [id, req.user!.id]
  );
  const a = rows[0];
  if (!a) return res.status(404).json({ error: "Not found" });
  res.json({ filename: a.filename, text: a.extracted_text || "(Không trích xuất được nội dung văn bản từ file này.)" });
});

const postUpload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: 20 * 1024 * 1024, files: 3, fields: 20, parts: 24 },
  fileFilter: (_req, file, cb) => {
    const e = uploadExtension(file.originalname);
    if (file.fieldname === "image") cb(null, IMAGE_EXTENSIONS.has(e));
    else if (file.fieldname === "video") cb(null, /^video\//.test(file.mimetype));
    else if (file.fieldname === "doc") cb(null, PDF_EXTENSIONS.has(e));
    else cb(null, false);
  },
});

apiRouter.post(
  "/posts",
  requireAuth,
  postUpload.fields([{ name: "image", maxCount: 1 }, { name: "video", maxCount: 1 }, { name: "doc", maxCount: 1 }]), validateUploads,
  async (req, res) => {
    const content = String(req.body?.content || "").trim().slice(0, 5000);
    const files = req.files as { [k: string]: Express.Multer.File[] } | undefined;
    const image = files?.image?.[0];
    const video = files?.video?.[0];
    const doc = files?.doc?.[0];
    if (!content && !image && !video && !doc) return res.status(400).json({ error: "Hãy nhập nội dung hoặc đính kèm ảnh/video/tài liệu." });

    const docOriginal = doc ? uploadName(doc.originalname) : null;
    const text = doc ? await extractText(doc.buffer, uploadExtension(doc.originalname)) : "";
    const key = req.get("Idempotency-Key");
    const submission = await submitOnce(`post:${req.user!.id}`, key, key ? submissionDigest(content,image,video,doc) : "", async q => {
      const inserted = await q<{ id: number; created_at: string }>(
        `INSERT INTO posts (user_id, content, image_data, image_mime, video_data, video_mime, doc_data, doc_mime, doc_original)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) RETURNING id, created_at`,
        [req.user!.id, content, image?.buffer || null, image?.mimetype || null,
          video?.buffer || null, video?.mimetype || null, doc?.buffer || null, doc?.mimetype || null, docOriginal],
      );
      if (docOriginal) await queuePublication(q, `community:post:${inserted[0].id}`, {
        title: docOriginal, description: text || docOriginal, instructor: req.user!.name, platform: "Cộng đồng",
      });
      return inserted[0];
    });
    if (submission.conflict) return res.status(409).json({ error: "Idempotency key không hợp lệ hoặc đã dùng cho nội dung khác." });
    const post = submission.result;
    res.json({
      ok: true,
      post: {
        id: post.id, content, author: req.user!.name,
        has_image: !!image, has_doc: !!doc, doc_original: docOriginal,
        likes: 0, liked: false, comments: [], created_at: post.created_at, user_id: req.user!.id,
      },
    });
    if (submission.created) broadcast("post_new", { id: post.id, author: req.user!.name }, req.user!.id);
  }
);

apiRouter.get("/media/post/:id/image", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(404).send("Not found");
  const rows = await query<{ image_data: Buffer | null; image_mime: string | null }>(
    "SELECT image_data, image_mime FROM posts WHERE id = $1", [id]
  );
  const p = rows[0];
  if (!p || !p.image_data) return res.status(404).send("Not found");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
  res.setHeader("Content-Type", p.image_mime || "application/octet-stream");
  res.setHeader("Cache-Control", "private, max-age=86400");
  res.send(p.image_data);
});

apiRouter.get("/media/post/:id/doc", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(404).send("Not found");
  const rows = await query<{ doc_data: Buffer | null; doc_mime: string | null; doc_original: string | null }>(
    "SELECT doc_data, doc_mime, doc_original FROM posts WHERE id = $1", [id]
  );
  const p = rows[0];
  if (!p || !p.doc_data) return res.status(404).send("Not found");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Content-Type", p.doc_mime || "application/octet-stream");
  res.setHeader("Content-Disposition", `attachment; filename*=UTF-8''${encodeURIComponent(p.doc_original || "tai-lieu")}`);
  res.send(p.doc_data);
});

apiRouter.get("/media/post/:id/video", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(404).send("Not found");
  await sendVideo(req, res, "posts", id);
});

apiRouter.post("/posts/:id/like", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(400).json({ error: "ID không hợp lệ." });
  const uid = req.user!.id;
  const has = await query("SELECT 1 FROM post_likes WHERE post_id = $1 AND user_id = $2", [id, uid]);
  let liked: boolean;
  if (has.length) {
    await query("DELETE FROM post_likes WHERE post_id = $1 AND user_id = $2", [id, uid]);
    liked = false;
  } else {
    await query("INSERT INTO post_likes (post_id, user_id) VALUES ($1,$2) ON CONFLICT DO NOTHING", [id, uid]);
    liked = true;
  }
  const [{ n }] = await query<{ n: number }>("SELECT count(*)::int AS n FROM post_likes WHERE post_id = $1", [id]);
  res.json({ ok: true, liked, count: n });
  broadcast("post_like", { postId: id, count: n });
});

apiRouter.post("/posts/:id/comments", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  const content = String(req.body?.content || "").trim().slice(0, 2000);
  if (Number.isNaN(id) || !content) return res.status(400).json({ error: "Bình luận trống." });
  const rows = await query<{ id: number; created_at: string }>(
    "INSERT INTO post_comments (post_id, user_id, content) VALUES ($1,$2,$3) RETURNING id, created_at",
    [id, req.user!.id, content]
  );
  res.json({ ok: true, comment: { id: rows[0].id, author: req.user!.name, content, created_at: rows[0].created_at } });
  broadcast("post_comment", { postId: id, author: req.user!.name, content }, req.user!.id);
});

apiRouter.delete("/posts/:id", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(400).json({ error: "ID không hợp lệ." });
  const rows = await query<{ user_id: number }>("SELECT user_id FROM posts WHERE id = $1", [id]);
  const p = rows[0];
  if (!p) return res.status(404).json({ error: "Không tìm thấy bài viết." });
  const own = p.user_id === req.user!.id;
  if (!own && !canModerate(req))
    return res.status(403).json({ error: "Không có quyền xóa bài này." });
  const deleted = own
    ? await query("DELETE FROM posts WHERE id = $1 AND user_id = $2 RETURNING id", [id, req.user!.id])
    : await withTransaction(async q => {
      await lockOperator(q, req);
      const removed = await q("DELETE FROM posts WHERE id = $1 RETURNING id", [id]);
      if (removed.length) await recordAdminAction(q, req, "post.delete", id, true);
      return removed;
    });
  if (!deleted.length) return res.status(404).json({ error: "Không tìm thấy bài viết." });
  res.json({ ok: true });
});

apiRouter.post("/courses/:id/lessons", requireAuth, async (req, res) => {
  const courseId = parseInt(req.params.id, 10);
  const { parseYouTubeId } = await import("../services/social");
  const ytId = parseYouTubeId(String(req.body?.url || ""));
  const title = String(req.body?.title || "").trim().slice(0, 200) || "Bài học video";
  if (Number.isNaN(courseId) || !ytId) return res.status(400).json({ error: "Link YouTube không hợp lệ." });
  const exists = await query("SELECT 1 FROM courses_available WHERE item_id = $1", [courseId]);
  if (!exists.length) return res.status(404).json({ error: "Khóa học không tồn tại." });
  const approved = canModerate(req);
  const rows = await withCourseProgress(courseId, async q => {
    if (approved) await lockOperator(q, req);
    const inserted = await q<{ id: number }>(
      "INSERT INTO lessons (course_id, title, youtube_id, added_by, approved) VALUES ($1,$2,$3,$4,$5) RETURNING id",
      [courseId, title, ytId, req.user!.id, approved]
    );
    if (approved) {
      await syncCourseEnrollments(courseId, q);
      await recordAdminAction(q, req, "lesson.create_approved", inserted[0].id, true);
    }
    return inserted;
  });
  if (!approved) return res.json({ ok: true, pending: true });
  res.json({ ok: true, lesson: { id: rows[0].id, title, youtube_id: ytId, done: false } });
});

apiRouter.post("/lessons/:id/complete", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(400).json({ error: "ID không hợp lệ." });
  const rows = await query<{ course_id: number; approved: boolean }>(
    "SELECT course_id, approved FROM lessons WHERE id = $1", [id],
  );
  if (!rows.length || !rows[0].approved) return res.status(404).json({ error: "Bài học không tồn tại." });
  const undo = req.body?.undo === true || req.body?.undo === "true";
  const p = await withCourseProgress(rows[0].course_id, async q => {
    // Recheck after taking the course lock: approval/deletion may have changed while waiting.
    const [lesson] = await q<{ approved: boolean }>("SELECT approved FROM lessons WHERE id = $1", [id]);
    if (!lesson?.approved) return null;
    if (undo) await q("DELETE FROM lesson_progress WHERE user_id = $1 AND lesson_id = $2", [req.user!.id, id]);
    else await q("INSERT INTO lesson_progress (user_id, lesson_id) VALUES ($1,$2) ON CONFLICT DO NOTHING", [req.user!.id, id]);
    return recomputeLessonProgress(req.user!.id, rows[0].course_id, q);
  });
  if (!p) return res.status(404).json({ error: "Bài học không tồn tại." });
  res.json({ ok: true, done: !undo, ...p });
});

apiRouter.delete("/lessons/:id", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(400).json({ error: "ID không hợp lệ." });
  const rows = await query<{ course_id: number; added_by: number | null; approved: boolean }>(
    "SELECT course_id, added_by, approved FROM lessons WHERE id = $1", [id]
  );
  const l = rows[0];
  if (!l) return res.status(404).json({ error: "Không tìm thấy." });
  const moderator = canModerate(req);
  if (l.added_by !== req.user!.id && !moderator)
    return res.status(403).json({ error: "Không có quyền xóa bài học này." });
  // Nội dung đã duyệt là tài sản của khóa học: người đóng góp không thể rút nó khỏi người học.
  if (l.approved && !moderator)
    return res.status(403).json({ error: "Bài học đã được duyệt; cần admin để xóa." });
  const result = await withCourseProgress(l.course_id, async q => {
    // Recheck authorization under the same lock that protects an administrator's approval.
    const [current] = await q<{ added_by: number | null; approved: boolean }>(
      "SELECT added_by, approved FROM lessons WHERE id = $1", [id]);
    if (!current) return { denied: 404, me: undefined };
    if (!moderator && (current.added_by !== req.user!.id || current.approved))
      return { denied: 403, me: undefined };
    const needsAdmin = current.added_by !== req.user!.id || current.approved;
    if (needsAdmin) await lockOperator(q, req);
    await q("DELETE FROM lessons WHERE id = $1", [id]);
    // Removing an approved lesson changes every learner's denominator, not only the deleter's.
    if (current.approved) await syncCourseEnrollments(l.course_id, q);
    const [me] = await q<{ status: string; progress: number }>(
      "SELECT status, progress FROM enrollments WHERE user_id = $1 AND course_id = $2",
      [req.user!.id, l.course_id],
    );
    if (needsAdmin) await recordAdminAction(q, req, "lesson.delete", id, true);
    return { denied: 0, me };
  });
  if (result.denied) return res.status(result.denied).json({ error: "Bài học không tồn tại hoặc không có quyền xóa." });
  const me = result.me;
  res.json({ ok: true, ...(me || {}) });
});

apiRouter.use((err: unknown, _req: Request, res: Response, next: NextFunction) => {
  if (err instanceof multer.MulterError) {
    const msg = err.code === "LIMIT_FILE_SIZE"
      ? "File quá lớn (ảnh ≤ 15MB, tài liệu ≤ 10MB)."
      : "Tải lên không hợp lệ: " + err.message;
    res.status(400).json({ error: msg });
    return;
  }
  next(err);
});

apiRouter.use(handleOperatorRevocation);
