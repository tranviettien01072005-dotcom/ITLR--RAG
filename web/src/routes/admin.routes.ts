import { validateUploads } from "../middleware/uploads";
import { Router, type Request } from "express";
import { lockOperator, handleOperatorRevocation, recordAdminAction } from "../services/admin-audit";
import { randomUUID } from "node:crypto";
import jwt from "jsonwebtoken";
import multer from "multer";
import { query, withTransaction } from "../db/pool";
import { env } from "../config/env";
import { requireAdminAccess, ADM_VER, passcodeMatches } from "../middleware/auth";
import { authLimiter } from "../middleware/security";
import { parseYouTubeId } from "../services/social";
import { syncCourseEnrollments, withCourseProgress } from "../services/lesson-progress";
import { revokeUser } from "../services/realtime";
import { PDF_EXTENSIONS, uploadExtension, uploadName } from "../services/upload-files";
import { extractText } from "../services/dataset";
import { queuePublication, submissionDigest, submitOnce } from "../services/catalog-publication";
import { AdminStats, AdminFileRow, AdminUserRow, AdminPostRow, BlobRow } from "../db/types";

export const adminRouter = Router();

const adminUpload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: 20 * 1024 * 1024, files: 1, fields: 20, parts: 22 },
  fileFilter: (_req, file, cb) => cb(null, PDF_EXTENSIONS.has(uploadExtension(file.originalname))),
});
const PAGE_SIZE = 40;

/** Only same-origin referers may drive post-action redirects (CWE-601). */
export function safeRefererPath(referer: string | undefined, fallback: string): string {
  if (!referer) return fallback;
  try {
    const target = new URL(referer);
    const origin = new URL(env.appOrigin).origin;
    return target.origin === origin ? target.pathname + target.search : fallback;
  } catch {
    return fallback;
  }
}

const backTo = (req: { get(h: string): string | undefined }, fallback: string) =>
  safeRefererPath(req.get("referer"), fallback);

function allowOperator(req: import("express").Request, res: import("express").Response) {
  if (!env.isProd || req.user?.role === "admin") return true;
  if (!req.user) res.redirect("/login?next=%2Fadmin%2Flogin");
  else res.status(403).render("error", { title: "403", message: "Tài khoản cần quyền quản trị." });
  return false;
}

adminRouter.get("/login", (req, res) => {
  if (!allowOperator(req, res)) return;
  if (res.locals.isAdmin) return res.redirect("/admin");
  res.render("admin-login", { title: "Admin", error: "" });
});

adminRouter.post("/login", authLimiter, (req, res) => {
  if (!allowOperator(req, res)) return;
  if (!passcodeMatches(req.body?.passcode)) {
    return res.status(401).render("admin-login", { title: "Admin", error: "Sai passcode." });
  }
  const token = jwt.sign({ adm: true, v: ADM_VER, uid: req.user?.id, tv: req.user?.token_version }, env.jwtSecret, { expiresIn: "1d" });
  res.cookie("adm", token, {
    httpOnly: true,
    sameSite: "lax",
    secure: env.isProd,
    maxAge: 24 * 60 * 60 * 1000,
  });
  res.redirect("/admin");
});

adminRouter.post("/logout", (_req, res) => {
  res.clearCookie("adm");
  res.redirect("/");
});

adminRouter.get("/", requireAdminAccess, async (_req, res) => {
  const [[stats], files, users, posts] = await Promise.all([
    query<AdminStats>(`SELECT
        (SELECT count(*) FROM users)::int          AS users,
        (SELECT count(*) FROM courses)::int        AS courses,
        (SELECT count(*) FROM enrollments)::int    AS enrollments,
        (SELECT count(*) FROM conversations)::int  AS conversations,
        (SELECT count(*) FROM messages)::int       AS messages,
        (SELECT count(*) FROM posts)::int          AS posts,
        (SELECT count(*) FROM post_comments)::int  AS comments,
        (SELECT count(*) FROM attachments)::int    AS attachments`),
    query<AdminFileRow>(
      `SELECT 'attachment' AS kind, a.id, a.filename AS name, a.mime, octet_length(a.data) AS bytes,
              u.email AS uploader, a.created_at, ('Khóa #' || a.course_id) AS context
         FROM attachments a LEFT JOIN users u ON u.id = a.user_id
       UNION ALL
       SELECT 'post-image', p.id, 'ảnh bài viết', p.image_mime, octet_length(p.image_data),
              u.email, p.created_at, ('Bài #' || p.id)
         FROM posts p JOIN users u ON u.id = p.user_id WHERE p.image_data IS NOT NULL
       UNION ALL
       SELECT 'post-doc', p.id, p.doc_original, p.doc_mime, octet_length(p.doc_data),
              u.email, p.created_at, ('Bài #' || p.id)
         FROM posts p JOIN users u ON u.id = p.user_id WHERE p.doc_data IS NOT NULL
       ORDER BY created_at DESC`,
    ),
    query<AdminUserRow>("SELECT id, name, email, role, created_at FROM users ORDER BY id"),
    query<AdminPostRow>(
      `SELECT p.id, u.name AS author, left(p.content, 60) AS content, p.created_at,
              (p.image_data IS NOT NULL) AS img, p.doc_original AS doc
         FROM posts p JOIN users u ON u.id = p.user_id ORDER BY p.id DESC`,
    ),
  ]);
  res.render("admin", { title: "Quản trị", stats, files, users, posts });
});

adminRouter.get("/file/:kind/:id/download", requireAdminAccess, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  const kind = req.params.kind;
  if (Number.isNaN(id)) return res.status(404).send("Not found");
  let row: BlobRow | undefined;
  if (kind === "attachment") {
    row = (
      await query<BlobRow>("SELECT filename, mime, data FROM attachments WHERE id=$1", [id])
    )[0];
  } else if (kind === "post-image") {
    row = (
      await query<BlobRow>(
        "SELECT 'image' AS filename, image_mime AS mime, image_data AS data FROM posts WHERE id=$1",
        [id],
      )
    )[0];
  } else if (kind === "post-doc") {
    row = (
      await query<BlobRow>(
        "SELECT doc_original AS filename, doc_mime AS mime, doc_data AS data FROM posts WHERE id=$1",
        [id],
      )
    )[0];
  }
  if (!row || !row.data) return res.status(404).send("Not found");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Content-Type", row.mime || "application/octet-stream");
  res.setHeader(
    "Content-Disposition",
    `attachment; filename*=UTF-8''${encodeURIComponent(row.filename || "file")}`,
  );
  res.send(row.data);
});

async function mutate(req: Request, action: string, sql: string, id: number, params: unknown[] = [id]) {
  return withTransaction(async q => {
    await lockOperator(q, req);
    const rows = await q(sql + " RETURNING id", params);
    if (rows.length) await recordAdminAction(q, req, action, id);
    return rows.length > 0;
  });
}

adminRouter.post("/file/:kind/:id/delete", requireAdminAccess, async (req, res) => {
  const id = Number(req.params.id);
  if (Number.isSafeInteger(id)) {
    if (req.params.kind === "attachment") await mutate(req, "attachment.delete", "DELETE FROM attachments WHERE id=$1", id);
    else if (req.params.kind === "post-image") await mutate(req, "post.remove_image",
      "UPDATE posts SET image_data=NULL, image_mime=NULL WHERE id=$1 AND image_data IS NOT NULL", id);
    else if (req.params.kind === "post-doc") await mutate(req, "post.remove_document",
      "UPDATE posts SET doc_data=NULL, doc_mime=NULL, doc_original=NULL WHERE id=$1 AND doc_data IS NOT NULL", id);
  }
  res.redirect("/admin");
});

adminRouter.post("/user/:id/role", requireAdminAccess, async (req, res) => {
  const id = Number(req.params.id), role = req.body?.role;
  if (!Number.isSafeInteger(id) || (role !== "admin" && role !== "user")) {
    return res.status(400).send("Vai trò hoặc tài khoản không hợp lệ.");
  }
  const changed = await mutate(req, role === "admin" ? "user.grant_admin" : "user.revoke_admin",
    "UPDATE users SET role=$2, token_version=token_version+1 WHERE id=$1 AND role IS DISTINCT FROM $2", id, [id, role]);
  if (changed) revokeUser(id);
  res.redirect("/admin");
});

adminRouter.post("/user/:id/delete", requireAdminAccess, async (req, res) => {
  const id = Number(req.params.id);
  if (Number.isSafeInteger(id) && await mutate(req, "user.delete", "DELETE FROM users WHERE id=$1", id)) revokeUser(id);
  res.redirect("/admin");
});

adminRouter.post("/post/:id/delete", requireAdminAccess, async (req, res) => {
  const id = Number(req.params.id);
  if (Number.isSafeInteger(id)) await mutate(req, "post.delete", "DELETE FROM posts WHERE id=$1", id);
  res.redirect("/admin");
});

interface CatalogItem {
  item_id: number;
  title: string;
  category: string;
  level: string | null;
  n: number;
  pending: number;
}

async function renderCatalog(
  req: import("express").Request,
  res: import("express").Response,
  kind: "course" | "doc",
) {
  const type = kind === "course" ? "Khóa học" : "Tài liệu";
  const q = String(req.query.q || "").trim();
  const requestedPage = parseInt(String(req.query.page || "1"), 10) || 1;
  const params: unknown[] = [type];
  let where = "type = $1";
  if (q) {
    params.push("%" + q + "%");
    where += ` AND title ILIKE $${params.length}`;
  }
  const [{ total }] = await query<{ total: number }>(
    `SELECT count(*)::int AS total FROM courses WHERE ${where}`,
    params,
  );
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const page = Math.min(pages, Math.max(1, requestedPage));
  const items = await query<CatalogItem>(
    `SELECT item_id, title, category, level FROM courses WHERE ${where} ORDER BY item_id LIMIT ${PAGE_SIZE} OFFSET ${(page - 1) * PAGE_SIZE}`,
    params,
  );
  const ids = items.map((i) => i.item_id);
  if (ids.length) {
    const tbl = kind === "course" ? "lessons" : "attachments";
    const counts = await query<{ course_id: number; n: number; pending: number }>(
      `SELECT course_id, count(*)::int AS n, count(*) FILTER (WHERE NOT approved)::int AS pending
         FROM ${tbl} WHERE course_id = ANY($1::int[]) GROUP BY course_id`,
      [ids],
    );
    const map: Record<number, { n: number; pending: number }> = {};
    counts.forEach((c) => {
      map[c.course_id] = { n: c.n, pending: c.pending };
    });
    items.forEach((it) => {
      it.n = map[it.item_id]?.n || 0;
      it.pending = map[it.item_id]?.pending || 0;
    });
  }
  res.render("admin-catalog", {
    title: kind === "course" ? "Khóa học" : "Mục tài liệu",
    kind,
    items,
    q,
    page,
    pages,
    total,
  });
}
adminRouter.get("/courses", requireAdminAccess, (req, res) => renderCatalog(req, res, "course"));
adminRouter.get("/docs", requireAdminAccess, (req, res) => renderCatalog(req, res, "doc"));

async function renderManage(
  req: import("express").Request,
  res: import("express").Response,
  kind: "course" | "doc",
) {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id))
    return res.status(404).render("error", { title: "404", message: "Không hợp lệ." });
  const [course] = await query(
    "SELECT item_id, title, type, category, level, description, platform, instructor, link FROM courses WHERE item_id = $1",
    [id],
  );
  if (!course)
    return res.status(404).render("error", { title: "404", message: "Không tìm thấy mục này." });
  let lessons: unknown[] = [],
    attachments: unknown[] = [];
  if (kind === "course") {
    lessons = await query(
      "SELECT id, title, youtube_id, approved FROM lessons WHERE course_id = $1 ORDER BY approved, id",
      [id],
    );
  } else {
    attachments = await query(
      `SELECT a.id, a.filename, a.mime, a.size, a.approved, u.email AS uploader
         FROM attachments a LEFT JOIN users u ON u.id = a.user_id WHERE a.course_id = $1 ORDER BY a.approved, a.id DESC`,
      [id],
    );
  }
  res.render("admin-manage", { title: course.title, kind, course, lessons, attachments, uploadKey: randomUUID() });
}
adminRouter.get("/courses/:id", requireAdminAccess, (req, res) => renderManage(req, res, "course"));
adminRouter.get("/docs/:id", requireAdminAccess, (req, res) => renderManage(req, res, "doc"));

adminRouter.post("/courses/:id/lessons", requireAdminAccess, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  const ytId = parseYouTubeId(String(req.body?.url || ""));
  const title =
    String(req.body?.title || "")
      .trim()
      .slice(0, 200) || "Bài học video";
  if (!Number.isNaN(id) && ytId) {
    await withCourseProgress(id, async q => {
      await lockOperator(q, req);
      const [lesson] = await q<{ id: number }>(
        "INSERT INTO lessons (course_id, title, youtube_id, approved) VALUES ($1,$2,$3,true) RETURNING id",
        [id, title, ytId],
      );
      await syncCourseEnrollments(id, q);
      await recordAdminAction(q, req, "lesson.create_approved", lesson.id);
    });
  }
  res.redirect("/admin/courses/" + id);
});

adminRouter.post(
  "/docs/:id/attachments",
  requireAdminAccess,
  adminUpload.single("file"), validateUploads,
  async (req, res) => {
    const id = parseInt(req.params.id, 10);
    if (!Number.isNaN(id) && req.file) {
      const original = uploadName(req.file.originalname);
      const text = await extractText(req.file.buffer, uploadExtension(original));
      const file = req.file;
      const key = req.get("Idempotency-Key") ?? req.body?.request_key;
      const submission = await submitOnce(`admin-attachment:${id}`, key, key ? submissionDigest("", file) : "", async q => {
        await lockOperator(q, req);
        const [attachment] = await q<{id:number}>(
          `INSERT INTO attachments (course_id, user_id, filename, mime, size, data, extracted_text, approved)
           VALUES ($1,NULL,$2,$3,$4,$5,$6,true) RETURNING id`,
          [id, original, file.mimetype, file.size, file.buffer, text || null],
        );
        await queuePublication(q, `community:attachment:${attachment.id}`, {
          title: original, description: text || original, instructor: "Admin", platform: `Khóa học #${id}`,
        });
        await recordAdminAction(q, req, "attachment.create_approved", attachment.id);
        return attachment.id;
      });
      if (submission.conflict) return res.status(409).send("Idempotency key không hợp lệ hoặc đã dùng.");
    }
    res.redirect("/admin/docs/" + id);
  },
);

adminRouter.get("/pending", requireAdminAccess, async (_req, res) => {
  const [lessons, attachments] = await Promise.all([
    query(`SELECT l.id, l.title, l.youtube_id, l.course_id, c.title AS course_title, u.email AS uploader
             FROM lessons l JOIN courses c ON c.item_id = l.course_id LEFT JOIN users u ON u.id = l.added_by
            WHERE NOT l.approved ORDER BY l.id`),
    query(`SELECT a.id, a.filename, a.mime, a.size, a.course_id, c.title AS course_title, u.email AS uploader
             FROM attachments a JOIN courses c ON c.item_id = a.course_id LEFT JOIN users u ON u.id = a.user_id
            WHERE NOT a.approved ORDER BY a.id`),
  ]);
  res.render("admin-pending", { title: "Chờ duyệt", lessons, attachments });
});

adminRouter.post("/lessons/:id/approve", requireAdminAccess, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (!Number.isNaN(id)) {
    const [lesson] = await query<{ course_id: number }>("SELECT course_id FROM lessons WHERE id = $1", [id]);
    if (lesson) await withCourseProgress(lesson.course_id, async q => {
      await lockOperator(q, req);
      const r = await q<{ course_id: number }>(
        "UPDATE lessons SET approved = true WHERE id = $1 AND NOT approved RETURNING course_id", [id],
      );
      // Approving adds a denominator to every learner's progress in this course.
      if (r[0]) {
        await syncCourseEnrollments(r[0].course_id, q);
        await recordAdminAction(q, req, "lesson.approve", id);
      }
    });
  }
  res.redirect(backTo(req, "/admin/pending"));
});
adminRouter.post("/lessons/:id/delete", requireAdminAccess, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (!Number.isNaN(id)) {
    const [lesson] = await query<{ course_id: number }>("SELECT course_id FROM lessons WHERE id = $1", [id]);
    if (lesson) await withCourseProgress(lesson.course_id, async q => {
      await lockOperator(q, req);
      const r = await q<{ course_id: number; approved: boolean }>(
        "DELETE FROM lessons WHERE id = $1 RETURNING course_id, approved", [id],
      );
      if (r[0]) await recordAdminAction(q, req, "lesson.delete", id);
      if (r[0]?.approved) await syncCourseEnrollments(r[0].course_id, q);
    });
  }
  res.redirect(backTo(req, "/admin/pending"));
});
adminRouter.post("/attachments/:id/approve", requireAdminAccess, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (!Number.isNaN(id)) {
    await withTransaction(async q => {
      await lockOperator(q, req);
      const [attachment] = await q<{ filename: string; course_id: number; extracted_text: string | null }>(
        "UPDATE attachments SET approved = true WHERE id = $1 AND NOT approved RETURNING filename, course_id, extracted_text",
        [id],
      );
      if (!attachment) return;
      await recordAdminAction(q, req, "attachment.approve", id);
      await queuePublication(q, `community:attachment:${id}`, {
        title: attachment.filename, description: attachment.extracted_text || attachment.filename,
        instructor: "Đóng góp", platform: `Khóa học #${attachment.course_id}`,
      });
    });
  }
  res.redirect(backTo(req, "/admin/pending"));
});
adminRouter.post("/attachments/:id/delete", requireAdminAccess, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (!Number.isNaN(id)) await mutate(req, "attachment.delete", "DELETE FROM attachments WHERE id = $1", id);
  res.redirect(backTo(req, "/admin/pending"));
});

adminRouter.use(handleOperatorRevocation);
