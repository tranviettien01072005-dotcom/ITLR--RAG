"""Deterministic plans selected from the learner project and goal.

The learner's self-assessment changes pace, hint depth and estimated duration,
not the acceptance bar. Each task has explicit deliverable, criteria and evidence.
"""

from __future__ import annotations

import math
import re
import unicodedata

from itlr.agent import deployment

from itlr.agent.contracts import (
    CriterionSpec,
    MilestoneSpec,
    PlanRequest,
    PlanResponse,
    ResourceRef,
    TaskSpec,
)

PROJECT_TITLE = "API quản lý chi tiêu bằng Python/FastAPI"

MILESTONE_REASONS = (
    "Có luồng đọc và ghi cơ bản để kiểm tra các thay đổi sau đó.",
    "Chốt dữ liệu hợp lệ và cách trả lỗi trước khi lưu dữ liệu.",
    "Giữ dữ liệu sau khi ứng dụng khởi động lại.",
    "Giới hạn quyền ghi sau khi luồng đọc và lưu đã ổn định.",
    "Ghi lại cách chạy và các trường hợp cần kiểm tra trước khi bàn giao.",
)

RESOURCE_QUERIES = {
    1: "FastAPI tạo endpoint POST GET dữ liệu Python",
    2: "FastAPI Pydantic validation HTTPException xử lý lỗi",
    3: "SQLite Python FastAPI lưu dữ liệu database",
    4: "FastAPI API key authentication HTTPBearer bảo vệ endpoint",
    5: "pytest FastAPI TestClient kiểm thử endpoint",
}


def project_for_goal(goal: str) -> str:
    normalized = ''.join(c for c in unicodedata.normalize('NFD', goal.lower())
                         if unicodedata.category(c) != 'Mn').replace('đ', 'd')
    return ('deploy-app' if re.search(r'\b(deploy(?:ment)?|docker|devops|trien khai)\b', normalized)
            else 'expense-api')


def resolve_project(req: PlanRequest) -> str:
    return project_for_goal(req.goal) if req.project_slug == 'auto' else req.project_slug


def resource_queries(req: PlanRequest) -> dict[int, str]:
    return deployment.RESOURCE_QUERIES if resolve_project(req) == 'deploy-app' else RESOURCE_QUERIES


def _c(cid: str, label: str, kind: str, target: str = "", required: bool = True) -> CriterionSpec:
    return CriterionSpec(id=cid, label=label, kind=kind, target=target, required=required)


def _tasks(level: str) -> list[MilestoneSpec]:
    beginner = level == "beginner"
    hint = (lambda a, b, c: [a, b, c]) if beginner else (lambda a, b, c: [b, c])
    minutes = 90 if beginner else 60
    return [
        MilestoneSpec(
            position=1,
            title="Endpoint đầu tiên",
            outcome="Dựng một ứng dụng FastAPI chạy được với hai endpoint đọc/ghi cơ bản.",
            tasks=[
                TaskSpec(
                    slug="first-post-endpoint",
                    title="Dựng API và endpoint POST /expenses",
                    brief=("Tạo file main.py với FastAPI app. Viết endpoint POST /expenses nhận dữ liệu "
                           "chi tiêu và trả về bản ghi vừa tạo. Ở bước này chưa cần database."),
                    deliverable="Nội dung main.py (có thể kèm ghi chú cách chạy).",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("route-post", "Có endpoint POST /expenses", "route", "POST /expenses"),
                        _c("record-shape", "Handler POST trả về bản ghi (dict có id/title/amount)",
                           "response", "record POST /expenses"),
                        _c("no-stub", "Hàm xử lý không còn pass/TODO/NotImplemented", "quality", "no_stub"),
                    ],
                    evidence_requirements=[
                        "Dòng khai báo decorator của endpoint.",
                        "Dòng return trong đúng handler POST trả dict/model của bản ghi.",
                    ],
                    hint_ladder=hint(
                        "Bắt đầu bằng `from fastapi import FastAPI` và `app = FastAPI()`.",
                        "Khai báo `@app.post(\"/expenses\")` ngay trên một hàm `def create_expense(...)`.",
                        "Trả về một dict có `id`, `title`, `amount` để kiểm tra bằng mắt trước.",
                    ),
                    resources=[],
                ),
                TaskSpec(
                    slug="first-get-endpoint",
                    title="Thêm GET /expenses trả danh sách",
                    brief=("Thêm endpoint GET /expenses trả về danh sách chi tiêu trong bộ nhớ. "
                           "Danh sách phải là list (JSON array), kể cả khi rỗng."),
                    deliverable="Nội dung main.py có cả POST và GET /expenses.",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("route-get", "Có endpoint GET /expenses", "route", "GET /expenses"),
                        _c("list-return", "Handler GET /expenses trả về list/JSON array",
                           "response", "list GET /expenses"),
                        _c("no-stub", "Không còn pass/TODO trong handler", "quality", "no_stub"),
                    ],
                    evidence_requirements=[
                        "Dòng decorator GET /expenses.",
                        "Dòng return trả về list hoặc biến list.",
                    ],
                    hint_ladder=hint(
                        "Khai báo một list rỗng ở cấp module, ví dụ `expenses = []`.",
                        "Dùng `@app.get(\"/expenses\")` và trả về chính list đó.",
                        "Nếu dùng `return []` trực tiếp, vẫn phải có endpoint đúng đường dẫn.",
                    ),
                    resources=[],
                ),
            ],
        ),
        MilestoneSpec(
            position=2,
            title="Validation và xử lý lỗi",
            outcome="Mô tả dữ liệu bằng Pydantic và trả lỗi có mã HTTP rõ ràng.",
            tasks=[
                TaskSpec(
                    slug="expense-schema",
                    title="Định nghĩa schema chi tiêu",
                    brief=("Tạo model Pydantic cho chi tiêu với ít nhất các trường title, amount và category. "
                           "Endpoint POST phải dùng model này thay vì nhận dict tự do."),
                    deliverable="Định nghĩa model và endpoint sử dụng model đó.",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("pydantic-model", "Endpoint POST dùng model Pydantic", "validation",
                           "pydantic_model_used"),
                        _c("required-fields", "Model có title và amount (và category)", "validation", "fields"),
                        _c("no-stub", "Không còn pass/TODO", "quality", "no_stub"),
                    ],
                    evidence_requirements=[
                        "Dòng khai báo class kế thừa BaseModel.",
                        "Các trường title, amount, category trong model.",
                    ],
                    hint_ladder=hint(
                        "Import `BaseModel` từ `pydantic`.",
                        "Khai báo `class Expense(BaseModel):` với các trường có kiểu dữ liệu.",
                        "Đổi tham số endpoint thành `expense: Expense` để FastAPI tự validate.",
                    ),
                    resources=[],
                ),
                TaskSpec(
                    slug="http-errors",
                    title="Trả lỗi 404 và lỗi dữ liệu rõ ràng",
                    brief=("Thêm endpoint lấy một chi tiêu theo id (GET /expenses/{expense_id}) và trả 404 "
                           "khi không tìm thấy. Dữ liệu sai kiểu phải được từ chối (400/422)."),
                    deliverable="Nội dung main.py có nhánh lỗi 404 và validation.",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("error-404", "Handler GET chi tiết trả HTTP 404", "error",
                           "404 GET /expenses/{expense_id}"),
                        _c("error-400", "Có nhánh trả 400 hoặc 422", "error", "400"),
                        _c("pydantic-model", "Dữ liệu vào được validate bằng model", "validation",
                           "pydantic_model_used"),
                    ],
                    evidence_requirements=[
                        "Dòng raise/trả về lỗi 404.",
                        "Dòng raise/trả về lỗi 400 hoặc 422.",
                    ],
                    hint_ladder=hint(
                        "Dùng `raise HTTPException(status_code=404, detail=...)`.",
                        "Dùng `raise HTTPException(status_code=422, detail=...)` cho dữ liệu không hợp lệ.",
                        "Đặt nhánh 404 sau khi tìm kiếm trong danh sách.",
                    ),
                    resources=[],
                ),
            ],
        ),
        MilestoneSpec(
            position=3,
            title="Lưu trữ database",
            outcome="Thay bộ nhớ tạm bằng SQLite và đọc lại dữ liệu sau khi ghi.",
            tasks=[
                TaskSpec(
                    slug="sqlite-write",
                    title="Lưu chi tiêu vào SQLite",
                    brief=("Tạo bảng expenses trong SQLite và ghi bản ghi mới khi gọi POST /expenses. "
                           "Không lưu mật khẩu hay secret trong code."),
                    deliverable="Nội dung main.py dùng sqlite3 để ghi dữ liệu.",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("storage-write", "Có lệnh ghi/commit vào database", "storage",
                           "write POST /expenses"),
                        _c("route-post", "Endpoint POST /expenses vẫn tồn tại", "route", "POST /expenses"),
                        _c("no-secret", "Không hardcode secret", "security", "no_secret"),
                    ],
                    evidence_requirements=[
                        "Dòng tạo bảng/INSERT/commit.",
                        "Dòng decorator POST /expenses.",
                    ],
                    hint_ladder=hint(
                        "Dùng `sqlite3.connect(\"expenses.db\")` và `CREATE TABLE IF NOT EXISTS`.",
                        "Dùng câu INSERT có placeholder `?`, không nối chuỗi SQL.",
                        "Gọi `conn.commit()` sau khi ghi và đóng connection trong `finally`.",
                    ),
                    resources=[],
                ),
                TaskSpec(
                    slug="sqlite-read",
                    title="Đọc danh sách từ database",
                    brief=("Đổi GET /expenses để đọc dữ liệu từ SQLite thay vì list trong bộ nhớ. "
                           "Trả về list các dict."),
                    deliverable="Nội dung main.py có truy vấn SELECT và trả list.",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("storage-read", "Có truy vấn đọc dữ liệu", "storage",
                           "read GET /expenses"),
                        _c("route-get", "Endpoint GET /expenses tồn tại", "route", "GET /expenses"),
                        _c("list-return", "Trả về list/JSON array", "response", "list GET /expenses"),
                    ],
                    evidence_requirements=[
                        "Dòng SELECT/fetchall/fetchone.",
                        "Dòng return list đã dựng từ dữ liệu.",
                    ],
                    hint_ladder=hint(
                        "Dùng `cursor.execute(\"SELECT ... FROM expenses\")`.",
                        "Lấy `rows = cursor.fetchall()` rồi chuyển thành list dict.",
                        "Trả trực tiếp list dict từ endpoint GET.",
                    ),
                    resources=[],
                ),
            ],
        ),
        MilestoneSpec(
            position=4,
            title="Authentication",
            outcome="Bảo vệ endpoint ghi bằng API key và trả 401 khi thiếu/sai key.",
            tasks=[
                TaskSpec(
                    slug="api-key-guard",
                    title="Bảo vệ endpoint bằng API key",
                    brief=("Thêm dependency kiểm tra header Authorization hoặc X-API-Key. "
                           "Key đọc từ biến môi trường, không hardcode trong code."),
                    deliverable="Nội dung main.py có dependency auth và endpoint dùng dependency.",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("auth-dependency", "Có dependency kiểm tra key", "auth",
                           "dependency POST /expenses"),
                        _c("route-post", "Endpoint POST /expenses dùng dependency", "route", "POST /expenses"),
                        _c("no-secret", "Key không bị hardcode", "security", "no_secret"),
                    ],
                    evidence_requirements=[
                        "Dòng khai báo dependency/HTTPBearer/Depends.",
                        "Dòng endpoint có `Depends(...)`.",
                    ],
                    hint_ladder=hint(
                        "Dùng `HTTPBearer` từ `fastapi.security` để đọc Authorization header.",
                        "Viết `def require_key(credentials=Depends(bearer))` và so sánh với `os.environ`.",
                        "Gắn `dependencies=[Depends(require_key)]` vào endpoint POST.",
                    ),
                    resources=[],
                ),
                TaskSpec(
                    slug="auth-401",
                    title="Trả 401 khi thiếu hoặc sai key",
                    brief=("Khi header thiếu hoặc key không khớp, trả HTTP 401 với thông báo ngắn. "
                           "Không tiết lộ key đúng trong lỗi."),
                    deliverable="Nội dung main.py có nhánh 401 trong dependency auth.",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("error-401", "Có nhánh trả HTTP 401", "error", "401 POST /expenses"),
                        _c("auth-dependency", "Có dependency auth", "auth", "dependency POST /expenses"),
                        _c("no-secret", "Không hardcode hoặc log key", "security", "no_secret"),
                    ],
                    evidence_requirements=[
                        "Dòng raise HTTPException(status_code=401, ...).",
                        "Dòng đọc key từ biến môi trường.",
                    ],
                    hint_ladder=hint(
                        "Khi `credentials is None`, raise lỗi 401.",
                        "So sánh key bằng `secrets.compare_digest` thay vì `==` nếu có thể.",
                        "Không đưa giá trị key vào `detail` của lỗi.",
                    ),
                    resources=[],
                ),
            ],
        ),
        MilestoneSpec(
            position=5,
            title="Kiểm thử và hoàn thiện",
            outcome="Có test tối thiểu, README chạy được và không còn chỗ trống trong luồng chính.",
            tasks=[
                TaskSpec(
                    slug="endpoint-tests",
                    title="Viết test cho các endpoint",
                    brief=("Viết ít nhất hai test dùng FastAPI TestClient: một test tạo chi tiêu, "
                           "một test trường hợp lỗi (404 hoặc 401/422)."),
                    deliverable="Nội dung file test (có thể gộp chung file nộp).",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("tests-present", "Có ít nhất hai hàm test_* có assertion", "tests", "present"),
                        _c("tests-assert", "Test có assertion", "tests", "assert"),
                        _c("tests-client", "Test dùng FastAPI TestClient", "tests", "client"),
                        _c("no-stub", "Test không còn pass/TODO", "quality", "no_stub"),
                    ],
                    evidence_requirements=[
                        "Các dòng def test_*.",
                        "Các dòng assert/expect.",
                    ],
                    hint_ladder=hint(
                        "Dùng `from fastapi.testclient import TestClient` và `client = TestClient(app)`.",
                        "Test thành công nên kiểm tra `response.status_code == 200`.",
                        "Test lỗi nên kiểm tra 404/401/422 tương ứng.",
                    ),
                    resources=[],
                ),
                TaskSpec(
                    slug="readme-run",
                    title="README và hướng dẫn chạy",
                    brief=("Viết README ngắn: mục tiêu API, cách cài đặt, cách chạy bằng uvicorn, "
                           "và một ví dụ request. Không đưa key thật vào README."),
                    deliverable="Nội dung README.md (markdown).",
                    estimated_minutes=minutes,
                    criteria=[
                        _c("docs-readme", "Có tiêu đề markdown", "docs", "readme"),
                        _c("docs-run", "Có lệnh chạy rõ ràng", "docs", "run"),
                        _c("no-secret", "Không có secret thật", "security", "no_secret"),
                    ],
                    evidence_requirements=[
                        "Dòng tiêu đề # ...",
                        "Dòng lệnh uvicorn/python -m/pytest.",
                    ],
                    hint_ladder=hint(
                        "Bắt đầu bằng `# API quản lý chi tiêu`.",
                        "Thêm mục `## Chạy` với lệnh `uvicorn main:app --reload`.",
                        "Thêm ví dụ `curl` nhưng để key ở dạng biến môi trường.",
                    ),
                    resources=[],
                ),
            ],
        ),
    ]


def build_plan(req: PlanRequest, resources: dict[int, list[ResourceRef]] | None = None) -> PlanResponse:
    resources = resources or {}
    project = resolve_project(req)
    is_deployment = project == "deploy-app"
    milestones = deployment.tasks(req.level) if is_deployment else _tasks(req.level)
    reasons = deployment.MILESTONE_REASONS if is_deployment else MILESTONE_REASONS
    elapsed = 60 if req.level == "beginner" else 0
    for milestone in milestones:
        minutes = sum(task.estimated_minutes for task in milestone.tasks)
        first_week = elapsed // req.weekly_minutes + 1
        elapsed += minutes
        last_week = math.ceil(elapsed / req.weekly_minutes)
        window = str(first_week) if first_week == last_week else f"{first_week}–{last_week}"
        milestone.outcome += (
            f" Vì sao: {reasons[milestone.position - 1]}"
            f" Dự kiến tuần {window} ({minutes} phút)."
        )
        refs = list(resources.get(milestone.position, []))[:2]
        if not refs:
            continue
        for task in milestone.tasks:
            task.resources = refs

    weeks = math.ceil(elapsed / req.weekly_minutes)
    got_resources = sum(1 for m in milestones if m.tasks and m.tasks[0].resources)
    resource_status = ("ok" if got_resources == len(milestones)
                       else "partial" if got_resources else "unavailable")
    self_note = {0: "tự đánh giá mới bắt đầu", 1: "tự đánh giá đã làm quen",
                 2: "tự đánh giá khá tự tin"}[req.self_rating]
    assumptions = [
        ("Thực hành deploy ứng dụng có sẵn, không yêu cầu đổi ngôn ngữ hoặc framework."
         if is_deployment else "Dự án: API quản lý chi tiêu bằng Python/FastAPI."),
        f"Đầu vào: quiz {req.quiz_score}/3, {self_note}, {req.weekly_minutes} phút/tuần.",
        "Quiz và tự đánh giá chỉ điều chỉnh nhịp và độ chi tiết gợi ý; không chứng nhận năng lực.",
        "Đánh giá bài nộp là review tĩnh bằng AST/luật; hệ thống không chạy code của bạn.",
        "Tài nguyên chỉ lấy từ catalog nguồn thật; thiếu tài nguyên không chặn nhiệm vụ.",
    ]
    if req.weekly_minutes < 180:
        assumptions.append("Nhịp học dưới 3 giờ/tuần: dự kiến nhiều tuần hơn; không giảm tiêu chí.")
    if req.level == "beginner":
        assumptions.append("Có 60 phút bổ sung cho việc làm quen môi trường và đọc lỗi.")
    return PlanResponse(
        project_slug=project,
        title=deployment.PROJECT_TITLE if is_deployment else PROJECT_TITLE,
        summary=(f"Kế hoạch {len(milestones)} mốc, "
                 f"{sum(len(m.tasks) for m in milestones)} nhiệm vụ, dự kiến {weeks} tuần "
                 f"với {req.weekly_minutes} phút/tuần. Mục tiêu: {req.goal}"),
        assumptions=assumptions,
        mode="rule_based+retrieval" if got_resources else "rule_based",
        resource_status=resource_status,
        estimated_weeks=weeks,
        milestones=milestones,
        limits=[
            "Không chạy code, không kiểm chứng hành vi runtime; kết quả ghi rõ review tĩnh.",
            "Không thay thế đánh giá của giảng viên/người chấm thật.",
            "LLM chỉ soạn phản hồi; kết quả đạt/chưa đạt do rubric server-side quyết định.",
        ],
    )
