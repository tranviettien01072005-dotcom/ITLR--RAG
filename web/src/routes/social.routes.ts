import { validateUploads } from "../middleware/uploads";
import { Router, Request, Response, NextFunction } from "express";
import multer from "multer";
import { z } from "zod";
import { query, withTransaction } from "../db/pool";
import { requireAuth, signToken, setAuthCookie } from "../middleware/auth";
import { friendStatus, areFriends } from "../services/social";
import { fetchPosts } from "../services/posts";
import { sendToUser, isOnline } from "../services/realtime";
import { sendBufferWithRange } from "../services/http-range";
import { IMAGE_EXTENSIONS, PDF_EXTENSIONS, uploadExtension, uploadName } from "../services/upload-files";
import { UserCard, ProfileRow, DmRow, DmMediaRow, DmSharedPost, DmSharedCourse } from "../db/types";

export const socialRouter = Router();

const avatarUpload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: 4 * 1024 * 1024, files: 1, fields: 20, parts: 22 },
  fileFilter: (_req, file, cb) => cb(null, /^image\//.test(file.mimetype)),
});

const DM_PAGE_SIZE = 200;
const DM_EXPORT_LIMIT = 10_000;

const dmUpload = multer({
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

const DM_COLS = `id, sender_id, content, created_at, read_at,
  (image_data IS NOT NULL) AS has_image,
  (video_data IS NOT NULL) AS has_video,
  (doc_data   IS NOT NULL) AS has_doc, doc_original,
  shared_post_id, shared_course_id`;

async function enrichMessages(rows: DmRow[]): Promise<DmRow[]> {
  if (!rows.length) return rows;
  const postIds = [...new Set(rows.map((r) => r.shared_post_id).filter(Boolean))];
  const courseIds = [...new Set(rows.map((r) => r.shared_course_id).filter(Boolean))];

  const posts: Record<number, DmSharedPost> = {};
  if (postIds.length) {
    const ps = await query<DmSharedPost>(
      `SELECT p.id, left(p.content, 160) AS content, u.name AS author,
              (p.image_data IS NOT NULL) AS has_image, (p.video_data IS NOT NULL) AS has_video,
              (p.doc_data IS NOT NULL) AS has_doc
         FROM posts p JOIN users u ON u.id = p.user_id WHERE p.id = ANY($1::int[])`,
      [postIds]
    );
    ps.forEach((p) => (posts[p.id] = p));
  }
  const courses: Record<number, DmSharedCourse> = {};
  if (courseIds.length) {
    const cs = await query<DmSharedCourse>(
      "SELECT item_id, title, type, category FROM courses WHERE item_id = ANY($1::int[])",
      [courseIds]
    );
    cs.forEach((c) => (courses[c.item_id] = c));
  }
  rows.forEach((r) => {
    r.post = r.shared_post_id ? posts[r.shared_post_id] || null : null;
    r.course = r.shared_course_id ? courses[r.shared_course_id] || null : null;
  });
  return rows;
}

socialRouter.get("/api/avatar/:id", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(404).end();
  const rows = await query<{ avatar_data: Buffer | null; avatar_mime: string | null }>(
    "SELECT avatar_data, avatar_mime FROM users WHERE id = $1", [id]
  );
  const u = rows[0];
  if (!u || !u.avatar_data) return res.status(404).end();
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
  res.setHeader("Cache-Control", "private, max-age=120");
  res.setHeader("Content-Type", u.avatar_mime || "image/jpeg");
  res.send(u.avatar_data);
});

socialRouter.post("/api/account/avatar", requireAuth, avatarUpload.single("avatar"), validateUploads, async (req, res) => {
  if (!req.file) return res.status(400).json({ error: "Chỉ nhận ảnh (≤ 4MB)." });
  await query("UPDATE users SET avatar_data = $1, avatar_mime = $2 WHERE id = $3",
    [req.file.buffer, req.file.mimetype, req.user!.id]);
  res.redirect("/account");
});

socialRouter.post("/account/profile", requireAuth, async (req, res) => {
  const name = String(req.body?.name || "").trim().slice(0, 80);
  if (name) {
    await query("UPDATE users SET name = $1 WHERE id = $2", [name, req.user!.id]);
    setAuthCookie(res, signToken({ ...req.user!, name }));
  }
  res.redirect("/account");
});

socialRouter.get("/u/:id", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(404).render("error", { title: "404", message: "Không tìm thấy người dùng." });
  const rows = await query<ProfileRow>(
    `SELECT id, name, email, role, created_at, (avatar_data IS NOT NULL) AS has_avatar FROM users WHERE id = $1`, [id]
  );
  const profile = rows[0];
  if (!profile) return res.status(404).render("error", { title: "404", message: "Không tìm thấy người dùng." });

  const [[fc], posts] = await Promise.all([
    query<{ n: number }>(
      "SELECT count(*)::int AS n FROM friendships WHERE status='accepted' AND (requester_id=$1 OR addressee_id=$1)", [id]
    ),
    fetchPosts(req.user!.id, id),
  ]);
  const status = await friendStatus(req.user!.id, id);
  res.render("profile", { title: profile.name, profile, posts, status, friendCount: fc.n });
});

socialRouter.post("/api/friends/request", requireAuth, async (req, res) => {
  const parsed = z.coerce.number().int().positive().max(2147483647).safeParse(req.body?.to);
  if (!parsed.success) return res.status(400).json({ error: "Không hợp lệ." });
  const to = parsed.data;
  const me = req.user!.id;
  if (Number.isNaN(to) || to === me) return res.status(400).json({ error: "Không hợp lệ." });
  const exists = await query("SELECT 1 FROM users WHERE id = $1", [to]);
  if (!exists.length) return res.status(404).json({ error: "Người dùng không tồn tại." });
  const intro = String(req.body?.intro || "").trim().slice(0, 300);
  const result = await withTransaction(async q => {
    // Both directions take the same pair lock before reading, so reciprocal requests
    // cannot both observe an empty relationship in separate database snapshots.
    await q("SELECT pg_advisory_xact_lock($1, $2)", [Math.min(me, to), Math.max(me, to)]);
    const status = await friendStatus(me, to, q);
    if (status !== "none") return { created: false, status };
    const inserted = await q(
      "INSERT INTO friendships (requester_id, addressee_id, status, intro) VALUES ($1,$2,'pending',$3) ON CONFLICT DO NOTHING RETURNING id",
      [me, to, intro || null]
    );
    return { created: inserted.length > 0, status: "pending_out" };
  });
  if (!result.created) return res.status(409).json({ error: "Đã có quan hệ kết bạn.", status: result.status });
  res.json({ ok: true, status: "pending_out" });
  sendToUser(to, "friend_request", { from: me, name: req.user!.name, intro: intro || "" });
});

socialRouter.post("/api/friends/accept", requireAuth, async (req, res) => {
  const from = parseInt(req.body?.from, 10);
  if (Number.isNaN(from)) return res.status(400).json({ error: "Không hợp lệ." });
  await query(
    "UPDATE friendships SET status='accepted' WHERE requester_id=$1 AND addressee_id=$2 AND status='pending'",
    [from, req.user!.id]
  );
  res.json({ ok: true });
  sendToUser(from, "friend_accept", { by: req.user!.id, name: req.user!.name });
});

socialRouter.post("/api/friends/remove", requireAuth, async (req, res) => {
  const other = parseInt(req.body?.user, 10);
  if (Number.isNaN(other)) return res.status(400).json({ error: "Không hợp lệ." });
  await query(
    `DELETE FROM friendships
      WHERE (requester_id=$1 AND addressee_id=$2) OR (requester_id=$2 AND addressee_id=$1)`,
    [req.user!.id, other]
  );
  res.json({ ok: true, status: "none" });
});

socialRouter.get("/friends", requireAuth, async (req, res) => {
  const me = req.user!.id;
  const [incoming, friends] = await Promise.all([
    query<UserCard>(
      `SELECT u.id, u.name, f.intro, (u.avatar_data IS NOT NULL) AS has_avatar
         FROM friendships f JOIN users u ON u.id = f.requester_id
        WHERE f.addressee_id = $1 AND f.status = 'pending' ORDER BY f.created_at DESC`, [me]
    ),
    query<UserCard>(
      `SELECT u.id, u.name, (u.avatar_data IS NOT NULL) AS has_avatar
         FROM friendships f
         JOIN users u ON u.id = CASE WHEN f.requester_id = $1 THEN f.addressee_id ELSE f.requester_id END
        WHERE f.status = 'accepted' AND (f.requester_id = $1 OR f.addressee_id = $1) ORDER BY u.name`, [me]
    ),
  ]);
  res.render("friends", { title: "Bạn bè", incoming, friends });
});

socialRouter.get("/messages", requireAuth, async (req, res) => {
  const me = req.user!.id;
  const friends = await query<UserCard>(
    `SELECT u.id, u.name, (u.avatar_data IS NOT NULL) AS has_avatar, u.last_seen
       FROM friendships f
       JOIN users u ON u.id = CASE WHEN f.requester_id = $1 THEN f.addressee_id ELSE f.requester_id END
      WHERE f.status = 'accepted' AND (f.requester_id = $1 OR f.addressee_id = $1) ORDER BY u.name`, [me]
  );
  friends.forEach((u) => (u.online = isOnline(u.id)));

  let active: UserCard | null = null;
  let messages: DmRow[] = [];
  const other = parseInt(req.query.u as string, 10);
  if (!Number.isNaN(other) && (await areFriends(me, other))) {
    const ur = await query<UserCard>(
      "SELECT id, name, (avatar_data IS NOT NULL) AS has_avatar, last_seen FROM users WHERE id = $1", [other]
    );
    active = ur[0] || null;
    if (active) {
      active.online = isOnline(active.id);
      const page = await query<DmRow>(
        `SELECT ${DM_COLS} FROM direct_messages
          WHERE (sender_id=$1 AND recipient_id=$2) OR (sender_id=$2 AND recipient_id=$1)
          ORDER BY id DESC LIMIT ${DM_PAGE_SIZE}`, [me, other]
      );
      messages = await enrichMessages(page.reverse());
      const read = await query<{ id: number }>(
        `UPDATE direct_messages SET read_at = now()
          WHERE recipient_id = $1 AND sender_id = $2 AND read_at IS NULL AND id = ANY($3::int[]) RETURNING id`,
        [me, other, messages.map(m => m.id)]
      );
      if (read.length) sendToUser(other, "dm_read", { by: me, ids: read.map(m => m.id), at: new Date().toISOString() });
    }
  }
  res.render("messages", { title: "Tin nhắn", friends, active, messages, me });
});

socialRouter.post(
  "/api/messages",
  requireAuth,
  dmUpload.fields([{ name: "image", maxCount: 1 }, { name: "video", maxCount: 1 }, { name: "doc", maxCount: 1 }]), validateUploads,
  async (req, res) => {
    const me = req.user!.id;
    const to = parseInt(req.body?.to, 10);
    if (Number.isNaN(to)) return res.status(400).json({ error: "Người nhận không hợp lệ." });
    if (!(await areFriends(me, to))) return res.status(403).json({ error: "Chỉ nhắn tin được với bạn bè." });

    const content = String(req.body?.content || "").trim().slice(0, 4000);
    const files = req.files as { [k: string]: Express.Multer.File[] } | undefined;
    const image = files?.image?.[0];
    const video = files?.video?.[0];
    const doc = files?.doc?.[0];

    let sharedPostId: number | null = parseInt(req.body?.shared_post_id, 10);
    if (Number.isNaN(sharedPostId)) sharedPostId = null;
    else if (!(await query("SELECT 1 FROM posts WHERE id=$1", [sharedPostId])).length) sharedPostId = null;

    let sharedCourseId: number | null = parseInt(req.body?.shared_course_id, 10);
    if (Number.isNaN(sharedCourseId)) sharedCourseId = null;
    else if (!(await query("SELECT 1 FROM courses WHERE item_id=$1", [sharedCourseId])).length)
      return res.status(404).json({ error: "Khóa học không tồn tại." });

    if (!content && !image && !video && !doc && !sharedPostId && !sharedCourseId) {
      return res.status(400).json({ error: "Hãy nhập nội dung hoặc đính kèm ảnh/video/tài liệu." });
    }

    const docOriginal = doc ? uploadName(doc.originalname) : null;
    const rows = await query<DmRow>(
      `INSERT INTO direct_messages
         (sender_id, recipient_id, content, image_data, image_mime, video_data, video_mime,
          doc_data, doc_mime, doc_original, shared_post_id, shared_course_id)
       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
       RETURNING ${DM_COLS}`,
      [me, to, content, image?.buffer || null, image?.mimetype || null, video?.buffer || null,
       video?.mimetype || null, doc?.buffer || null, doc?.mimetype || null, docOriginal,
       sharedPostId, sharedCourseId]
    );
    const [message] = await enrichMessages(rows);
    res.json({ ok: true, message });
    sendToUser(to, "dm", { from: me, fromName: req.user!.name, message });
  }
);

socialRouter.post("/api/messages/:userId/typing", requireAuth, async (req, res) => {
  const me = req.user!.id;
  const other = parseInt(req.params.userId, 10);
  if (Number.isNaN(other)) return res.status(400).json({ error: "Không hợp lệ." });
  if (!(await areFriends(me, other))) return res.status(403).json({ error: "Chỉ với bạn bè." });
  res.json({ ok: true });
  sendToUser(other, "typing", { from: me, name: req.user!.name });
});

const readMessagesSchema = z.object({
  ids: z.array(z.number().int().positive().max(2147483647)).min(1).max(DM_PAGE_SIZE),
}).strict();

socialRouter.post("/api/messages/:userId/read", requireAuth, async (req, res) => {
  const me = req.user!.id;
  const other = parseInt(req.params.userId, 10);
  if (Number.isNaN(other)) return res.status(400).json({ error: "Không hợp lệ." });
  const parsed = readMessagesSchema.safeParse(req.body);
  if (!parsed.success) return res.status(400).json({ error: "Cần danh sách tin nhắn đã hiển thị (tối đa 200)." });
  if (!(await areFriends(me, other))) return res.status(403).json({ error: "Chỉ với bạn bè." });
  const rows = await query<{ id: number }>(
    `UPDATE direct_messages SET read_at = now()
      WHERE recipient_id = $1 AND sender_id = $2 AND read_at IS NULL AND id = ANY($3::int[]) RETURNING id`,
    [me, other, [...new Set(parsed.data.ids)]]
  );
  res.json({ ok: true, count: rows.length });
  if (rows.length) sendToUser(other, "dm_read", { by: me, ids: rows.map(row => row.id), at: new Date().toISOString() });
});

function htmlEscape(s: string): string {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string)
  );
}

socialRouter.get("/api/messages/:userId/export", requireAuth, async (req, res) => {
  const me = req.user!.id;
  const other = parseInt(req.params.userId, 10);
  if (Number.isNaN(other)) return res.status(400).send("Không hợp lệ.");
  if (!(await areFriends(me, other))) return res.status(403).send("Chỉ tải được lịch sử với bạn bè.");

  const [meRow] = await query<{ name: string }>("SELECT name FROM users WHERE id=$1", [me]);
  const [otherRow] = await query<{ name: string }>("SELECT name FROM users WHERE id=$1", [other]);
  const page = await query<DmRow>(
    `SELECT ${DM_COLS} FROM direct_messages
      WHERE (sender_id=$1 AND recipient_id=$2) OR (sender_id=$2 AND recipient_id=$1)
      ORDER BY id DESC LIMIT ${DM_EXPORT_LIMIT}`,
    [me, other]
  );
  const msgs = await enrichMessages(page.reverse());
  const truncated = page.length === DM_EXPORT_LIMIT;

  const meName = htmlEscape(meRow?.name || "Tôi");
  const otherName = htmlEscape(otherRow?.name || "Bạn");
  const exportedAt = new Date().toLocaleString("vi-VN");
  const rows = msgs
    .map((m) => {
      const mine = m.sender_id === me;
      const who = mine ? meName : otherName;
      const time = new Date(m.created_at).toLocaleString("vi-VN");
      const parts: string[] = [];
      if (m.content) parts.push(htmlEscape(m.content));
      if (m.has_image) parts.push("🖼️ [Hình ảnh]");
      if (m.has_video) parts.push("🎬 [Video]");
      if (m.has_doc) parts.push("📎 [Tài liệu: " + htmlEscape(m.doc_original || "tài liệu") + "]");
      if (m.post) parts.push("↪ [Chia sẻ bài viết của " + htmlEscape(m.post.author) + "]");
      if (m.course) parts.push("📚 [Chia sẻ khóa học: " + htmlEscape(m.course.title) + "]");
      return `<div class="dm ${mine ? "me" : "them"}"><div class="who">${who} · <span>${htmlEscape(time)}</span></div><div class="bubble">${parts.join("<br>") || "(trống)"}</div></div>`;
    })
    .join("\n");

  const html = `<!DOCTYPE html><html lang="vi"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Lịch sử trò chuyện · ${meName} & ${otherName}</title>
<style>
  :root{--brand:#4f46e5;--ink:#0f1222;--muted:#6b7280;--line:#e7e9f0;--bg:#f6f7fb}
  *{box-sizing:border-box}
  body{margin:0;font-family:'Segoe UI',system-ui,-apple-system,Roboto,sans-serif;background:var(--bg);color:var(--ink);line-height:1.55}
  .wrap{max-width:760px;margin:0 auto;padding:24px 16px 64px}
  header{text-align:center;padding:24px;background:linear-gradient(135deg,#6366f1,#7c3aed);color:#fff;border-radius:18px;margin-bottom:20px;box-shadow:0 18px 40px rgba(99,102,241,.25)}
  header h1{margin:0 0 6px;font-size:1.3rem}
  header p{margin:0;opacity:.9;font-size:.9rem}
  .log{display:flex;flex-direction:column;gap:10px}
  .dm{max-width:78%;display:flex;flex-direction:column;gap:4px}
  .dm.me{align-self:flex-end;align-items:flex-end}
  .dm.them{align-self:flex-start}
  .who{font-size:.74rem;color:var(--muted);padding:0 6px}
  .bubble{padding:10px 14px;border-radius:16px;font-size:.95rem;overflow-wrap:anywhere;white-space:pre-wrap;box-shadow:0 1px 2px rgba(16,18,34,.06)}
  .dm.them .bubble{background:#fff;border:1px solid var(--line)}
  .dm.me .bubble{background:var(--brand);color:#fff}
  footer{text-align:center;color:var(--muted);font-size:.8rem;margin-top:28px}
</style></head>
<body><div class="wrap">
<header><h1>💬 Lịch sử trò chuyện</h1><p>${meName} &amp; ${otherName} · ${msgs.length} tin nhắn · Xuất lúc ${htmlEscape(exportedAt)}</p>${truncated ? "<p>Chỉ xuất 10.000 tin nhắn gần nhất.</p>" : ""}</header>
<div class="log">
${rows || '<p style="text-align:center;color:var(--muted)">Chưa có tin nhắn nào.</p>'}
</div>
<footer>Bản sao lưu cá nhân do bạn tải về từ Nền tảng học tập CNTT.</footer>
</div></body></html>`;

  const fname = `lich-su-tro-chuyen-${otherName}-${Date.now()}.html`.replace(/[^\w.-]+/g, "_");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  res.setHeader("Content-Disposition", `attachment; filename*=UTF-8''${encodeURIComponent(fname)}`);
  res.send(html);
});

socialRouter.get("/api/messages/:userId", requireAuth, async (req, res) => {
  const other = parseInt(req.params.userId, 10);
  const after = parseInt((req.query.after as string) || "0", 10) || 0;
  const before = parseInt((req.query.before as string) || "0", 10) || 0;
  if (Number.isNaN(other)) return res.status(400).json({ error: "Không hợp lệ." });
  if (!(await areFriends(req.user!.id, other))) return res.status(403).json({ error: "Chỉ xem được với bạn bè." });
  const page = before > 0
    ? await query<DmRow>(
        `SELECT ${DM_COLS} FROM direct_messages
          WHERE ((sender_id=$1 AND recipient_id=$2) OR (sender_id=$2 AND recipient_id=$1)) AND id < $3
          ORDER BY id DESC LIMIT ${DM_PAGE_SIZE + 1}`, [req.user!.id, other, before]
      )
    : await query<DmRow>(
        `SELECT ${DM_COLS} FROM direct_messages
          WHERE ((sender_id=$1 AND recipient_id=$2) OR (sender_id=$2 AND recipient_id=$1)) AND id > $3
          ORDER BY id LIMIT ${DM_PAGE_SIZE + 1}`, [req.user!.id, other, after]
      );
  const hasMore = page.length > DM_PAGE_SIZE;
  const rows = await enrichMessages(
    (hasMore ? page.slice(0, DM_PAGE_SIZE) : page).sort((a, b) => a.id - b.id)
  );
  res.json({ messages: rows, me: req.user!.id,
             has_more: before > 0 ? false : hasMore,
             has_older: before > 0 ? hasMore : undefined,
             next_before: before > 0 && hasMore ? rows[0]?.id ?? null : null });
});

socialRouter.get("/api/messages/media/:id/:kind", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  const kind = req.params.kind;
  if (Number.isNaN(id) || !["image", "video", "doc"].includes(kind)) return res.status(404).send("Not found");
  const rows = await query<DmMediaRow>(
    `SELECT sender_id, recipient_id, ${kind}_data AS data, ${kind}_mime AS mime, doc_original
       FROM direct_messages WHERE id=$1`, [id]
  );
  const m = rows[0];
  const me = req.user!.id;
  if (!m || !m.data) return res.status(404).send("Not found");
  if (m.sender_id !== me && m.recipient_id !== me) return res.status(403).send("Forbidden");

  if (kind === "video") {
    sendBufferWithRange(req, res, m.data, m.mime || "video/mp4");
    return;
  }

  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Content-Type", m.mime || "application/octet-stream");
  if (kind === "doc") {
    res.setHeader("Content-Disposition", `attachment; filename*=UTF-8''${encodeURIComponent(m.doc_original || "tai-lieu")}`);
  } else {
    res.setHeader("Cache-Control", "private, max-age=86400");
  }
  res.send(m.data);
});

socialRouter.get("/api/friends/list", requireAuth, async (req, res) => {
  const me = req.user!.id;
  const friends = await query<UserCard>(
    `SELECT u.id, u.name, (u.avatar_data IS NOT NULL) AS has_avatar
       FROM friendships f
       JOIN users u ON u.id = CASE WHEN f.requester_id = $1 THEN f.addressee_id ELSE f.requester_id END
      WHERE f.status = 'accepted' AND (f.requester_id = $1 OR f.addressee_id = $1) ORDER BY u.name`, [me]
  );
  res.json({ friends });
});

socialRouter.post("/api/posts/:id/share", requireAuth, async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (Number.isNaN(id)) return res.status(400).json({ error: "Không hợp lệ." });
  const src = await query<{ shared_from: number | null }>("SELECT shared_from FROM posts WHERE id = $1", [id]);
  if (!src.length) return res.status(404).json({ error: "Bài viết không tồn tại." });
  const origin = src[0].shared_from || id;
  const content = String(req.body?.content || "").trim().slice(0, 2000);
  await query("INSERT INTO posts (user_id, content, shared_from) VALUES ($1,$2,$3)", [req.user!.id, content, origin]);
  res.json({ ok: true });
});

socialRouter.use((err: unknown, _req: Request, res: Response, next: NextFunction) => {
  if (err instanceof multer.MulterError) {
    const msg = err.code === "LIMIT_FILE_SIZE"
      ? "File quá lớn (tối đa 60MB cho video, nhỏ hơn cho ảnh/tài liệu)."
      : "Tải lên không hợp lệ: " + err.message;
    res.status(400).json({ error: msg });
    return;
  }
  next(err);
});
