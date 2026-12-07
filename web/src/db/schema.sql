-- Schema nền tảng học tập CNTT. Chạy idempotent (IF NOT EXISTS) qua migrate.ts.

CREATE EXTENSION IF NOT EXISTS citext;

CREATE TABLE IF NOT EXISTS users (
  id            SERIAL PRIMARY KEY,
  email         CITEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  name          TEXT NOT NULL,
  role          TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Đổi/đặt lại mật khẩu tăng token_version để JWT cũ mất hiệu lực (idempotent cho DB cũ).
ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0;

-- Catalog đồng bộ từ data/it_learning_items.csv (nguồn chính trong Postgres).
CREATE TABLE IF NOT EXISTS courses (
  item_id     INTEGER PRIMARY KEY,
  title       TEXT NOT NULL,
  type        TEXT,
  level       TEXT,
  description TEXT,
  category    TEXT,
  topics      TEXT,
  instructor  TEXT,
  platform    TEXT,
  link        TEXT
);

CREATE INDEX IF NOT EXISTS idx_courses_category ON courses (category);
CREATE INDEX IF NOT EXISTS idx_courses_type     ON courses (type);

-- Khóa học người dùng đã lưu / đang học / hoàn thành.
CREATE TABLE IF NOT EXISTS enrollments (
  id         SERIAL PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  course_id  INTEGER NOT NULL REFERENCES courses (item_id) ON DELETE CASCADE,
  status     TEXT NOT NULL DEFAULT 'saved' CHECK (status IN ('saved', 'in_progress', 'completed')),
  progress   INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, course_id)
);

CREATE INDEX IF NOT EXISTS idx_enrollments_user ON enrollments (user_id);

-- Lịch sử hội thoại chatbot (mỗi user nhiều cuộc trò chuyện).
CREATE TABLE IF NOT EXISTS conversations (
  id         SERIAL PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  title      TEXT NOT NULL DEFAULT 'Cuộc trò chuyện mới',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS messages (
  id              SERIAL PRIMARY KEY,
  conversation_id INTEGER NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
  role            TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
  content         TEXT NOT NULL,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages (conversation_id, id);

-- Tài liệu người dùng tải lên đính kèm vào một khóa học/tài liệu.
CREATE TABLE IF NOT EXISTS attachments (
  id          SERIAL PRIMARY KEY,
  course_id   INTEGER NOT NULL REFERENCES courses (item_id) ON DELETE CASCADE,
  user_id     INTEGER REFERENCES users (id) ON DELETE SET NULL,
  filename    TEXT NOT NULL,        -- tên gốc người dùng tải lên
  mime        TEXT,
  size        INTEGER,
  data        BYTEA NOT NULL,       -- NỘI DUNG file lưu thẳng trong PostgreSQL (để deploy đa máy)
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_attachments_course ON attachments (course_id);

-- ── Blog cộng đồng IT: bài viết · thích · bình luận ───────────────────────────
CREATE TABLE IF NOT EXISTS posts (
  id           SERIAL PRIMARY KEY,
  user_id      INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  content      TEXT NOT NULL DEFAULT '',
  image_data   BYTEA,                -- ảnh đính kèm (lưu thẳng trong PostgreSQL)
  image_mime   TEXT,
  doc_data     BYTEA,                -- tài liệu đính kèm (lưu thẳng trong PostgreSQL)
  doc_mime     TEXT,
  doc_original TEXT,                 -- tên gốc tài liệu (để hiển thị/tải xuống)
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_posts_created ON posts (created_at DESC);

CREATE TABLE IF NOT EXISTS post_likes (
  post_id INTEGER NOT NULL REFERENCES posts (id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  PRIMARY KEY (post_id, user_id)
);

CREATE TABLE IF NOT EXISTS post_comments (
  id         SERIAL PRIMARY KEY,
  post_id    INTEGER NOT NULL REFERENCES posts (id) ON DELETE CASCADE,
  user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  content    TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_comments_post ON post_comments (post_id, id);

-- Nội dung trích xuất từ file (PDF/DOCX/Excel) để xem inline + nạp vào dataset.
-- ALTER idempotent: áp dụng cho cả DB cũ lẫn mới.
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS extracted_text TEXT;

-- ── Mạng xã hội: avatar · video bài viết · chia sẻ · kết bạn · nhắn tin ────────
ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_data BYTEA;
ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_mime TEXT;
ALTER TABLE posts ADD COLUMN IF NOT EXISTS video_data BYTEA;
ALTER TABLE posts ADD COLUMN IF NOT EXISTS video_mime TEXT;
ALTER TABLE posts ADD COLUMN IF NOT EXISTS shared_from INTEGER REFERENCES posts (id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS friendships (
  id           SERIAL PRIMARY KEY,
  requester_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  addressee_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  status       TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted')),
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (requester_id, addressee_id),
  CHECK (requester_id <> addressee_id)
);
CREATE INDEX IF NOT EXISTS idx_friend_addressee ON friendships (addressee_id, status);

-- Lời giới thiệu kèm lời mời kết bạn (để người nhận biết lý do mà chấp nhận).
ALTER TABLE friendships ADD COLUMN IF NOT EXISTS intro TEXT;

CREATE TABLE IF NOT EXISTS direct_messages (
  id           SERIAL PRIMARY KEY,
  sender_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  recipient_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  content      TEXT NOT NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_dm_thread ON direct_messages (sender_id, recipient_id, id);

-- Tin nhắn đính kèm media + chia sẻ bài viết / khóa học vào đoạn chat (lưu thẳng trong PostgreSQL).
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS image_data  BYTEA;
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS image_mime  TEXT;
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS video_data  BYTEA;
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS video_mime  TEXT;
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS doc_data    BYTEA;
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS doc_mime    TEXT;
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS doc_original TEXT;
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS shared_post_id   INTEGER REFERENCES posts (id) ON DELETE SET NULL;
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS shared_course_id INTEGER REFERENCES courses (item_id) ON DELETE SET NULL;
ALTER TABLE direct_messages ALTER COLUMN content SET DEFAULT '';

-- Realtime: thời điểm người nhận đã đọc tin (cho "đã xem") + lần online gần nhất của user (presence).
ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS read_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen TIMESTAMPTZ;
-- Lọc nhanh tin chưa đọc theo người nhận (đánh dấu đã xem).
CREATE INDEX IF NOT EXISTS idx_dm_unread ON direct_messages (recipient_id, sender_id) WHERE read_at IS NULL;

-- ── Bài học video (YouTube) trong khóa học + tiến độ theo từng bài ─────────────
CREATE TABLE IF NOT EXISTS lessons (
  id         SERIAL PRIMARY KEY,
  course_id  INTEGER NOT NULL REFERENCES courses (item_id) ON DELETE CASCADE,
  title      TEXT NOT NULL,
  youtube_id TEXT NOT NULL,
  added_by   INTEGER REFERENCES users (id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_lessons_course ON lessons (course_id, id);

CREATE TABLE IF NOT EXISTS lesson_progress (
  user_id      INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  lesson_id    INTEGER NOT NULL REFERENCES lessons (id) ON DELETE CASCADE,
  completed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, lesson_id)
);

-- ── Duyệt đóng góp: admin thêm trực tiếp = approved; user đóng góp = chờ duyệt ──
-- Khi thêm cột LẦN ĐẦU dùng DEFAULT true để grandfather dữ liệu CŨ (đã có sẵn) thành approved;
-- ngay sau đó hạ DEFAULT về false để mọi bản ghi MỚI mặc định = chờ duyệt (fail-closed).
-- => Dù có đường insert nào quên truyền 'approved', nội dung user vẫn KHÔNG tự lên công khai.
ALTER TABLE lessons     ADD COLUMN IF NOT EXISTS approved BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE attachments ADD COLUMN IF NOT EXISTS approved BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE lessons     ALTER COLUMN approved SET DEFAULT false;
ALTER TABLE attachments ALTER COLUMN approved SET DEFAULT false;
CREATE INDEX IF NOT EXISTS idx_lessons_pending     ON lessons (course_id)     WHERE approved = false;
CREATE INDEX IF NOT EXISTS idx_attachments_pending ON attachments (course_id) WHERE approved = false;

-- ── Reset mật khẩu qua token (thay cho "tạo mật khẩu mới mail trực tiếp" cũ) ──
-- Chỉ lưu SHA-256(token); token gốc chỉ tồn tại trong email link, dùng MỘT lần.
CREATE TABLE IF NOT EXISTS password_resets (
  id         SERIAL PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  token_hash TEXT NOT NULL UNIQUE,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at    TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_password_resets_user ON password_resets (user_id);
CREATE INDEX IF NOT EXISTS idx_password_resets_pending ON password_resets (token_hash) WHERE used_at IS NULL;

-- One current learning goal per account; scoring is rule-based, not an accredited assessment.
CREATE TABLE IF NOT EXISTS learning_profiles (
  user_id INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
  track TEXT NOT NULL CHECK (track IN ('python', 'web', 'devops')),
  goal TEXT NOT NULL CHECK (char_length(goal) BETWEEN 5 AND 240),
  score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 3),
  level TEXT NOT NULL CHECK (level IN ('beginner', 'intermediate')),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Real resource provenance, never label legacy synthetic content as crawled.
ALTER TABLE courses ADD COLUMN IF NOT EXISTS origin TEXT NOT NULL DEFAULT 'legacy:synthetic';
ALTER TABLE courses ADD COLUMN IF NOT EXISTS crawl_license TEXT NOT NULL DEFAULT '';
ALTER TABLE courses ADD COLUMN IF NOT EXISTS crawl_lang TEXT NOT NULL DEFAULT '';
ALTER TABLE courses ADD COLUMN IF NOT EXISTS crawl_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE courses ADD COLUMN IF NOT EXISTS source_updated_at TEXT NOT NULL DEFAULT '';
ALTER TABLE courses ADD COLUMN IF NOT EXISTS source_fetched_at TEXT NOT NULL DEFAULT '';
ALTER TABLE messages ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

-- ── Hành trình dự án có agent ─────────────────────────────────────────────────
-- Mục tiêu/thời gian là tự khai báo; quiz và đánh giá đầu vào là rule-based.
ALTER TABLE learning_profiles ADD COLUMN IF NOT EXISTS weekly_minutes INTEGER NOT NULL DEFAULT 300;
ALTER TABLE learning_profiles ADD COLUMN IF NOT EXISTS self_rating INTEGER NOT NULL DEFAULT 1;
ALTER TABLE learning_profiles ADD COLUMN IF NOT EXISTS experience TEXT NOT NULL DEFAULT '';
ALTER TABLE learning_profiles ADD COLUMN IF NOT EXISTS project_slug TEXT NOT NULL DEFAULT 'expense-api';
ALTER TABLE learning_profiles ADD COLUMN IF NOT EXISTS survey JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE IF NOT EXISTS learning_plans (
  id              SERIAL PRIMARY KEY,
  user_id         INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  version         INTEGER NOT NULL CHECK (version > 0),
  status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded', 'completed')),
  project_slug    TEXT NOT NULL CHECK (project_slug IN ('expense-api', 'deploy-app')),
  track           TEXT NOT NULL DEFAULT 'python',
  goal            TEXT NOT NULL CHECK (char_length(goal) BETWEEN 5 AND 240),
  level           TEXT NOT NULL CHECK (level IN ('beginner', 'intermediate')),
  weekly_minutes  INTEGER NOT NULL CHECK (weekly_minutes BETWEEN 60 AND 2400),
  summary         TEXT NOT NULL,
  assumptions     JSONB NOT NULL DEFAULT '[]'::jsonb,
  agent_mode      TEXT NOT NULL DEFAULT 'rule_based',
  resource_status TEXT NOT NULL DEFAULT 'unavailable',
  estimated_weeks INTEGER NOT NULL DEFAULT 1 CHECK (estimated_weeks BETWEEN 1 AND 260),
  request_key     TEXT NOT NULL,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  activated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  superseded_at   TIMESTAMPTZ,
  UNIQUE (user_id, version),
  UNIQUE (user_id, request_key)
);
-- Một kế hoạch active cho mỗi user: retry không tạo hai kế hoạch song song.
CREATE UNIQUE INDEX IF NOT EXISTS idx_learning_plans_one_active
  ON learning_plans (user_id) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_learning_plans_user ON learning_plans (user_id, created_at DESC);

-- Upgrade the former single-project CHECK without rewriting existing plans.
DO $$ BEGIN
  ALTER TABLE learning_plans DROP CONSTRAINT IF EXISTS learning_plans_project_slug_check;
  ALTER TABLE learning_plans ADD CONSTRAINT learning_plans_project_slug_check
    CHECK (project_slug IN ('expense-api', 'deploy-app'));
END $$;

CREATE TABLE IF NOT EXISTS plan_milestones (
  id         SERIAL PRIMARY KEY,
  plan_id    INTEGER NOT NULL REFERENCES learning_plans (id) ON DELETE CASCADE,
  position   INTEGER NOT NULL CHECK (position > 0),
  title      TEXT NOT NULL,
  outcome    TEXT NOT NULL,
  status     TEXT NOT NULL DEFAULT 'locked' CHECK (status IN ('locked', 'active', 'completed')),
  UNIQUE (plan_id, position)
);

CREATE TABLE IF NOT EXISTS plan_tasks (
  id                   SERIAL PRIMARY KEY,
  plan_id              INTEGER NOT NULL REFERENCES learning_plans (id) ON DELETE CASCADE,
  milestone_id         INTEGER NOT NULL REFERENCES plan_milestones (id) ON DELETE CASCADE,
  position             INTEGER NOT NULL CHECK (position > 0),
  slug                 TEXT NOT NULL,
  title                TEXT NOT NULL,
  brief                TEXT NOT NULL,
  deliverable          TEXT NOT NULL,
  estimated_minutes    INTEGER NOT NULL DEFAULT 60 CHECK (estimated_minutes BETWEEN 15 AND 600),
  acceptance_criteria  JSONB NOT NULL DEFAULT '[]'::jsonb,
  evidence_requirements JSONB NOT NULL DEFAULT '[]'::jsonb,
  hint_ladder          JSONB NOT NULL DEFAULT '[]'::jsonb,
  resources            JSONB NOT NULL DEFAULT '[]'::jsonb,
  state                TEXT NOT NULL DEFAULT 'locked'
                        CHECK (state IN ('locked','available','in_progress','submitted','needs_revision','passed')),
  current_submission_id INTEGER,
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (plan_id, position),
  UNIQUE (plan_id, slug)
);
CREATE INDEX IF NOT EXISTS idx_plan_tasks_milestone ON plan_tasks (milestone_id, position);
CREATE INDEX IF NOT EXISTS idx_plan_tasks_current ON plan_tasks (plan_id, state);

CREATE TABLE IF NOT EXISTS task_submissions (
  id              SERIAL PRIMARY KEY,
  user_id         INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  task_id         INTEGER NOT NULL REFERENCES plan_tasks (id) ON DELETE CASCADE,
  attempt         INTEGER NOT NULL CHECK (attempt BETWEEN 1 AND 50),
  idempotency_key TEXT NOT NULL,
  content         TEXT NOT NULL CHECK (char_length(content) BETWEEN 1 AND 50000),
  language        TEXT NOT NULL DEFAULT 'python'
                   CHECK (language IN ('python','javascript','typescript','text')),
  status          TEXT NOT NULL DEFAULT 'evaluating'
                   CHECK (status IN ('evaluating','evaluated','failed','cancelled')),
  evaluation      JSONB,
  evaluation_mode TEXT,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  evaluated_at    TIMESTAMPTZ,
  UNIQUE (user_id, idempotency_key),
  UNIQUE (task_id, attempt)
);
CREATE INDEX IF NOT EXISTS idx_task_submissions_task ON task_submissions (task_id, id);
CREATE INDEX IF NOT EXISTS idx_task_submissions_user ON task_submissions (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS agent_runs (
  id          SERIAL PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  plan_id     INTEGER REFERENCES learning_plans (id) ON DELETE SET NULL,
  task_id     INTEGER REFERENCES plan_tasks (id) ON DELETE SET NULL,
  submission_id INTEGER REFERENCES task_submissions (id) ON DELETE SET NULL,
  kind        TEXT NOT NULL CHECK (kind IN ('plan','evaluation','coach','next_step')),
  status      TEXT NOT NULL DEFAULT 'running'
               CHECK (status IN ('running','succeeded','failed','cancelled','timed_out')),
  request_key TEXT,
  input_digest TEXT NOT NULL DEFAULT '',
  result      JSONB,
  error_code  TEXT NOT NULL DEFAULT '',
  started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ,
  UNIQUE (user_id, request_key)
);
CREATE INDEX IF NOT EXISTS idx_agent_runs_user ON agent_runs (user_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_runs_task ON agent_runs (task_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_runs_running ON agent_runs (user_id) WHERE status = 'running';

CREATE TABLE IF NOT EXISTS agent_run_steps (
  id          SERIAL PRIMARY KEY,
  run_id      INTEGER NOT NULL REFERENCES agent_runs (id) ON DELETE CASCADE,
  seq         INTEGER NOT NULL CHECK (seq > 0),
  tool        TEXT NOT NULL,
  status      TEXT NOT NULL CHECK (status IN ('succeeded','failed','timed_out','cancelled')),
  duration_ms INTEGER NOT NULL DEFAULT 0 CHECK (duration_ms >= 0),
  summary     TEXT NOT NULL DEFAULT '',
  error_code  TEXT NOT NULL DEFAULT '',
  UNIQUE (run_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_agent_steps_run ON agent_run_steps (run_id, seq);

CREATE TABLE IF NOT EXISTS task_messages (
  id         SERIAL PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  task_id    INTEGER NOT NULL REFERENCES plan_tasks (id) ON DELETE CASCADE,
  role       TEXT NOT NULL CHECK (role IN ('user','assistant')),
  content    TEXT NOT NULL CHECK (char_length(content) BETWEEN 1 AND 12000),
  metadata   JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_task_messages_task ON task_messages (task_id, id);
CREATE INDEX IF NOT EXISTS idx_task_messages_user ON task_messages (user_id, created_at DESC);

-- Transactional publication intents. A withdrawn source retains its numeric ID.
-- Web IDs grow down from INT_MAX; crawl's SQLite allocator grows up. Both
-- publishers verify ownership before importing a previously allocated ID.
CREATE SEQUENCE IF NOT EXISTS community_catalog_ids AS integer
  INCREMENT BY -1 MINVALUE 1073741824 MAXVALUE 2147483647 START WITH 2147483647 NO CYCLE;
CREATE TABLE IF NOT EXISTS catalog_publications (
  source_key text PRIMARY KEY,
  item_id integer UNIQUE,
  payload jsonb,
  pending boolean NOT NULL DEFAULT true
);
CREATE INDEX IF NOT EXISTS idx_catalog_publications_pending ON catalog_publications(source_key) WHERE pending;

CREATE OR REPLACE FUNCTION retire_catalog_source() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE catalog_publications SET pending=true, payload=NULL
    WHERE source_key=TG_ARGV[0] || OLD.id AND payload IS NOT NULL;
  RETURN NULL;
END;
$$;
CREATE OR REPLACE TRIGGER retire_attachment_catalog AFTER DELETE ON attachments FOR EACH ROW
  EXECUTE FUNCTION retire_catalog_source('community:attachment:');
CREATE OR REPLACE TRIGGER retire_post_catalog AFTER DELETE ON posts FOR EACH ROW
  EXECUTE FUNCTION retire_catalog_source('community:post:');
CREATE OR REPLACE TRIGGER retire_removed_post_document AFTER UPDATE OF doc_data ON posts FOR EACH ROW
  WHEN (OLD.doc_data IS NOT NULL AND NEW.doc_data IS NULL)
  EXECUTE FUNCTION retire_catalog_source('community:post:');

CREATE TABLE IF NOT EXISTS catalog_submission_requests (
  scope text NOT NULL,
  request_key text NOT NULL,
  digest text NOT NULL,
  result jsonb,
  PRIMARY KEY(scope, request_key)
);
ALTER TABLE catalog_submission_requests ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX IF NOT EXISTS idx_catalog_submission_requests_created_at ON catalog_submission_requests(created_at);

-- The coordinated release records its expected engine in the COPY transaction.
CREATE TABLE IF NOT EXISTS catalog_sync_release (
  singleton boolean PRIMARY KEY CHECK (singleton),
  version text NOT NULL CHECK (version ~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$'),
  manifest_sha256 text NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$')
);
ALTER TABLE courses ADD COLUMN IF NOT EXISTS catalog_active boolean NOT NULL DEFAULT true;

-- Tombstones keep enrollment FKs intact. Public catalog reads hide withdrawn sources.
CREATE OR REPLACE VIEW courses_available AS SELECT c.* FROM courses c WHERE c.catalog_active AND NOT EXISTS (
  SELECT 1 FROM catalog_publications p WHERE p.item_id=c.item_id AND p.payload IS NULL
);

-- Retain numeric operator identities even after account deletion.
CREATE TABLE IF NOT EXISTS admin_audit_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  actor_user_id integer,
  auth_mode text NOT NULL CHECK (auth_mode IN ('account', 'local_passcode')),
  action text NOT NULL,
  target_id integer NOT NULL,
  CHECK (auth_mode <> 'account' OR actor_user_id IS NOT NULL)
);
