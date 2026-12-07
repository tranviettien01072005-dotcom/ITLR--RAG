import type { QueryFn } from "../db/pool";
import { z } from "zod";

export const trackSchema = z.enum(["python", "web", "devops"]);
export type Track = z.infer<typeof trackSchema>;
export const tracks: Record<Track, string> = { python: "Lập trình Python", web: "Phát triển Web", devops: "Linux & DevOps" };
const quizzes = {
  python: [
    { prompt: "Kiểu nào lưu một dãy có thể thay đổi?", options: ["tuple", "list", "int"], correct: 1 },
    { prompt: "len([1, 2, 3]) trả về gì?", options: ["3", "2", "6"], correct: 0 },
    { prompt: "Từ khóa định nghĩa hàm trong Python?", options: ["function", "class", "def"], correct: 2 },
  ],
  web: [
    { prompt: "HTML dùng chủ yếu để làm gì?", options: ["Cấu trúc nội dung", "Truy vấn dữ liệu", "Mã hóa mạng"], correct: 0 },
    { prompt: "Thuộc tính CSS nào tạo khoảng cách bên trong phần tử?", options: ["margin", "padding", "display"], correct: 1 },
    { prompt: "Mã HTTP 404 có nghĩa gì?", options: ["Thành công", "Chuyển hướng", "Không tìm thấy"], correct: 2 },
  ],
  devops: [
    { prompt: "Lệnh nào liệt kê tệp trên Linux?", options: ["ls", "cd", "pwd"], correct: 0 },
    { prompt: "Git dùng để làm gì?", options: ["Lưu mật khẩu", "Quản lý phiên bản", "Cấp IP"], correct: 1 },
    { prompt: "Container thường đóng gói gì?", options: ["Chỉ mã nguồn", "Toàn bộ phần cứng", "Ứng dụng và các phụ thuộc"], correct: 2 },
  ],
} satisfies Record<Track, { prompt: string; options: string[]; correct: number }[]>;

export function publicQuiz(track: Track) {
  return quizzes[track].map(({ prompt, options }) => ({ prompt, options }));
}
export function assess(track: Track, input: unknown) {
  const answers = z.array(z.number().int().min(0).max(2)).length(3).parse(input);
  const score = answers.reduce((n, answer, i) => n + Number(answer === quizzes[track][i].correct), 0);
  return { score, level: score >= 2 ? "intermediate" : "beginner" } as const;
}

export const diagnosticSchema = z.object({
  track: trackSchema,
  goal: z.string().trim().min(5).max(240),
  answers: z.array(z.number().int().min(0).max(2)).length(3),
}).strict();
export const progressSchema = z.object({
  course_id: z.number().int().positive(),
  status: z.enum(["saved", "in_progress", "completed"]),
  progress: z.number().int().min(0).max(100),
}).strict().refine(v => v.status === "completed" ? v.progress === 100 : v.status === "saved" ? v.progress === 0 : v.progress < 100);

export interface LearningResource {
  item_id: number; title: string; description?: string | null; topics: string | null; level: string | null;
  progress: number | null; status: string | null; link?: string | null; platform?: string | null;
}
const plans = {
  python: [
    { title: "Nền tảng Python", outcome: "Biến, điều kiện, vòng lặp và cấu trúc dữ liệu.", terms: /python/i },
    { title: "Hàm và tổ chức chương trình", outcome: "Viết hàm, xử lý lỗi và chia nhỏ chương trình.", terms: /python/i },
    { title: "Thực hành dự án", outcome: "Xây dựng công cụ nhỏ; tự viết kiểm thử và README.", terms: /python/i },
  ],
  web: [
    { title: "HTML & CSS", outcome: "Dựng trang có cấu trúc, biểu mẫu và giao diện responsive.", terms: /html|css|web/i },
    { title: "JavaScript & trình duyệt", outcome: "DOM, sự kiện và gọi HTTP API.", terms: /javascript|typescript|web/i },
    { title: "Ứng dụng Web", outcome: "Kết nối frontend với backend và triển khai dự án.", terms: /react|node|web|frontend|backend/i },
  ],
  devops: [
    { title: "Linux & Git", outcome: "Làm việc với terminal và quản lý phiên bản.", terms: /linux|git|devops/i },
    { title: "Container", outcome: "Đóng gói ứng dụng và cấu hình môi trường.", terms: /docker|container|devops/i },
    { title: "Triển khai & vận hành", outcome: "Tự động hóa triển khai và theo dõi ứng dụng.", terms: /kubernetes|deploy|ci\/cd|devops/i },
  ],
};

// Match chapter paths/titles, not generic catalog topics or words such as "Basic" in datetime.
const pythonStages = [
  [/\/tutorial\/introduction\.html/i, /\/tutorial\/controlflow\.html/i, /\/tutorial\/datastructures\.html/i, /\/tutorial\/(?:interpreter|appetite)\.html/i, /python (?:basics|introduction)|introduction to python/i],
  [/\/tutorial\/modules\.html/i, /\/tutorial\/errors\.html/i, /\/library\/functions\.html|python functions/i, /\/tutorial\/(?:classes|venv)\.html/i, /python (?:modules|errors)/i],
  [/\/library\/csv\.html/i, /\/library\/json\.html/i, /\/library\/pathlib\.html/i, /\/tutorial\/inputoutput\.html/i, /\/library\/(?:unittest|doctest)\.html|python (?:testing|project)/i],
];
const beginner = /beginner|cơ bản|basic|intro/i;
const advanced = /advanced|nâng cao/i;

function pythonRank(resource: LearningResource, stage: number) {
  const text = `${resource.title} ${resource.link || ""}`;
  return pythonStages[stage].findIndex(pattern => pattern.test(text));
}

export interface RoadmapOptions {
  goal?: string;
  weeklyMinutes?: number;
  assessment?: { skills: Array<{ id: string; label: string; score: number; total: number; stage: number }> };
}

const practicePlans: Record<Track, Array<{ practice: string; deliverable: string }>> = {
  python: [
    { practice: "Viết hàm tính tổng chi tiêu từ một danh sách; thử danh sách rỗng và dữ liệu sai kiểu.", deliverable: "Một file Python kèm ba đầu vào, đầu ra mong đợi và kết quả tự chạy." },
    { practice: "Tách chương trình thành hàm và module; đọc file CSV, xử lý file thiếu và dòng không hợp lệ.", deliverable: "Các module cùng ví dụ dữ liệu và giải thích cách xử lý lỗi." },
    { practice: "Hoàn thiện công cụ xử lý CSV/JSON theo mục tiêu; viết kiểm thử cho luồng đúng và lỗi, rồi ghi README.", deliverable: "Mã nguồn, kiểm thử và hướng dẫn tái hiện; ghi rõ bước nào chưa chạy." },
  ],
  web: [
    { practice: "Dựng trang có biểu mẫu, label rõ ràng và bố cục dùng được trên màn hình nhỏ; thử điều hướng bằng bàn phím.", deliverable: "HTML/CSS, ảnh hai kích thước màn hình và ghi chú kiểm tra bàn phím." },
    { practice: "Dùng JavaScript xử lý form và gọi HTTP; hiển thị trạng thái đang tải, rỗng và lỗi mà không mất dữ liệu người dùng.", deliverable: "Trang tương tác kèm ba tình huống thành công, mất mạng và dữ liệu không hợp lệ." },
    { practice: "Kết nối giao diện với backend bạn chọn; kiểm tra dữ liệu phía server, quyền truy cập và hành vi sau reload.", deliverable: "Một tính năng hoàn chỉnh kèm bước tái hiện, kiểm thử và hướng dẫn chạy local." },
  ],
  devops: [
    { practice: "Trong thư mục thực hành riêng, dùng Git tạo nhánh và commit; xem log tiến trình, quyền file và cổng ứng dụng.", deliverable: "Nhật ký lệnh đã bỏ thông tin nhạy cảm, giải thích kết quả và cách quay lại commit cũ." },
    { practice: "Đóng gói ứng dụng có sẵn bằng Docker; tách cấu hình khỏi image, tránh chép secret và chỉ mở cổng local.", deliverable: "Dockerfile, .dockerignore và cấu hình chạy với giá trị mẫu; ghi lệnh build và lỗi thực tế nếu có." },
    { practice: "Triển khai vào môi trường local riêng, kiểm tra health và log; diễn tập restart rồi quay về phiên bản trước.", deliverable: "Runbook deploy/healthcheck/rollback với expected và observed; không coi running là healthy." },
  ],
};

export function buildRoadmap(track: Track, level: string, resources: LearningResource[], options: RoadmapOptions = {}) {
  const weeklyMinutes = Number.isFinite(options.weeklyMinutes)
    ? Math.min(2400, Math.max(60, Math.round(options.weeklyMinutes!))) : 300;
  const goal = (options.goal || "").trim().slice(0, 240);
  const normalizedGoal = goal.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const project = /\bdeploy(?:ment)?\b|trien khai|\bdocker\b|\bdevops\b/.test(normalizedGoal)
    ? "deploy-app" : /chi tieu|expenses?/.test(normalizedGoal) ? "expense-api" : null;
  let elapsed = 0;

  const used = new Set<number>();
  return plans[track].map((step, index) => {
    const candidates = resources.filter(r => !used.has(r.item_id) && step.terms.test(`${r.title} ${r.topics || ""}`) && (track !== "python" || pythonRank(r, index) >= 0));
    candidates.sort((a, b) => {
      if (track === "python") return pythonRank(a, index) - pythonRank(b, index) || a.item_id - b.item_id;
      const rank = (r: LearningResource) => beginner.test(`${r.level} ${r.title}`) ? 0 : advanced.test(`${r.level} ${r.title}`) ? 2 : 1;
      const target = index === 0 ? 0 : index === 1 ? 1 : 2;
      return Math.abs(rank(a) - target) - Math.abs(rank(b) - target) || a.item_id - b.item_id;
    });
    // Leave resources for later prerequisites when the real catalog is still small.
    const selected = candidates.slice(0, track === "python" || candidates.length > 3 ? 2 : 1);
    selected.forEach(r => used.add(r.item_id));
    const weakSkills = (options.assessment?.skills || []).filter(skill => skill.stage === index
      && Number.isFinite(skill.score) && Number.isFinite(skill.total)
      && skill.total > 0 && skill.score >= 0 && skill.score < skill.total);
    const reinforce = weakSkills.length > 0 || (!options.assessment && level === "beginner" && index === 0);
    const estimatedMinutes = [180, 240, 360][index] + (reinforce ? 90 : 0);
    const firstWeek = Math.floor(elapsed / weeklyMinutes) + 1;
    elapsed += estimatedMinutes;
    const lastWeek = Math.ceil(elapsed / weeklyMinutes);
    return {
      title: step.title, outcome: step.outcome,
      prerequisite: index ? plans[track][index - 1].title : "Không yêu cầu",
      suggestion: weakSkills.length
        ? `Cần củng cố: ${weakSkills.map(skill => skill.label).join(", ")}. Làm bài thực hành trước khi chuyển chặng.`
        : index === 0 && level === "intermediate" ? "Ôn nhanh nền tảng và tự kiểm tra đầu ra trước khi tiếp tục."
          : "Học theo thứ tự và tự kiểm tra đầu ra.",
      resources: selected, ...practicePlans[track][index], estimatedMinutes,
      focus: reinforce ? "reinforce" as const : "practice" as const,
      schedule: `Tuần ${firstWeek}${lastWeek > firstWeek ? `–${lastWeek}` : ""}`,
      goalContext: goal ? `Áp dụng đầu ra chặng này vào mục tiêu: ${goal}` : "Chọn một ví dụ nhỏ và lưu lại kết quả tự thực hành.",
      projectUrl: index === 2 && project ? `/journey?new=1&project=${project}` : null,
    };
  });
}

/** Two picks per earlier stage can overlap this stage. Keep four more to
 * distinguish the small-catalog one-pick rule even after removing those IDs. */
export async function loadRoadmapResources(q: QueryFn, userId: number, track: Track) {
  const params: unknown[] = [userId];
  const bind = (value: string) => "$" + params.push(value);
  const rank = track === "python" ? "" :
    `CASE WHEN difficulty ~* ${bind(beginner.source)} THEN 0 WHEN difficulty ~* ${bind(advanced.source)} THEN 2 ELSE 1 END`;
  const branches = plans[track].map((step, index) => {
    const topic = bind(step.terms.source);
    let priority = `abs((${rank}) - ${index})`;
    let matches = "";
    if (track === "python") {
      const patterns = pythonStages[index].map(pattern => bind(pattern.source));
      priority = "CASE " + patterns.map((p, i) => `WHEN heading ~* ${p} THEN ${i}`).join(" ") + " END";
      matches = ` AND heading ~* ANY(ARRAY[${patterns.join(",")}]::text[])`;
    }
    return `(SELECT item_id FROM eligible WHERE subject ~* ${topic}${matches}
             ORDER BY ${priority}, item_id LIMIT ${index * 2 + 4})`;
  });
  return q<LearningResource>(`WITH eligible AS MATERIALIZED (
    SELECT item_id, title || ' ' || coalesce(topics,'') AS subject,
           title || ' ' || link AS heading, coalesce(level,'') || ' ' || title AS difficulty
      FROM courses_available WHERE origin LIKE 'crawl:%' AND link ~ '^https?://'
  ), chosen AS (${branches.join(" UNION ")})
  SELECT c.item_id, c.title, c.topics, c.level, c.link, c.platform, e.progress, e.status
    FROM chosen JOIN courses_available c USING (item_id)
    LEFT JOIN enrollments e ON e.course_id=c.item_id AND e.user_id=$1`, params);
}
