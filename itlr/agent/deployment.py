"""Framework-neutral deployment practice; submitted evidence is reviewed statically."""
from itlr.agent.contracts import CriterionSpec, MilestoneSpec, TaskSpec

PROJECT_TITLE = "Triển khai ứng dụng có sẵn với Docker"
RESOURCE_QUERIES = {
    1: "Docker container application port environment prerequisites",
    2: "Dockerfile build image dockerignore non root user",
    3: "Docker Compose environment secrets ports volumes",
    4: "Docker Compose healthcheck logs curl application",
    5: "Docker deployment immutable image tag rollback restart",
}
MILESTONE_REASONS = (
    "Biết ứng dụng cần gì trước khi đóng gói, không viết lại theo framework khác.",
    "Tạo artifact có thể build lại từ cùng đầu vào.",
    "Tách cấu hình và secret khỏi image, giới hạn cổng của môi trường thực hành.",
    "Phân biệt container đang chạy với ứng dụng thực sự phản hồi.",
    "Có đường quay về phiên bản đã biết hoạt động khi bản mới lỗi.",
)


def _task(slug, title, brief, deliverable, target, evidence, hints, level):
    return TaskSpec(
        slug=slug, title=title, brief=brief, deliverable=deliverable,
        estimated_minutes=90 if level == 'beginner' else 60,
        criteria=[CriterionSpec(id='deploy-' + target.replace('_', '-'),
                                label=title, kind='deployment', target=target)],
        evidence_requirements=evidence, hint_ladder=hints if level == 'beginner' else hints[1:],
    )


def tasks(level: str) -> list[MilestoneSpec]:
    specs = [
        ("Chuẩn bị ứng dụng có sẵn", "Xác định cách chạy ứng dụng và phạm vi môi trường thực hành.", [
            ("deploy-app-contract", "Mô tả ứng dụng cần triển khai",
             "Chọn ứng dụng bạn đã có, bất kỳ ngôn ngữ hoặc framework nào. Nếu chưa có, dùng một trang HTML tĩnh. "
             "Ghi runtime, lệnh khởi động, cổng, đường dẫn kiểm tra và dữ liệu cần giữ. Chỉ thực hành trên máy local hoặc môi trường riêng được phép.",
             "Tài liệu app-contract ghi runtime, start_command, port, health_path và persistent_data (none nếu không có).",
             "app_contract", ["Mô tả runtime, lệnh chạy và cổng của ứng dụng.", "Đường dẫn kiểm tra và dữ liệu cần giữ."],
             ["Dùng ứng dụng hiện tại; không cần đổi framework.", "Tìm lệnh chạy trong README và xác định cổng ứng dụng lắng nghe.",
              "Ghi rõ start_command, port, health_path và persistent_data; chọn / nếu đó là trang kiểm tra thích hợp."]),
        ]),
        ("Đóng gói", "Viết Dockerfile và kiểm tra artifact build.", [
            ("deploy-dockerfile", "Đóng gói ứng dụng bằng Dockerfile",
             "Viết Dockerfile theo runtime đã chọn: base image có phiên bản, WORKDIR, COPY có chủ đích, "
             "USER không phải root và CMD hoặc ENTRYPOINT. Thêm .dockerignore để loại .env, .git và dữ liệu không cần. "
             "Tự build ở local; chỉ nộp cấu hình, lệnh và log đã bỏ secret, không nộp image hay credentials.",
             "Dockerfile và .dockerignore, cùng lệnh docker build với image tag cụ thể.",
             "dockerfile", ["Dockerfile và .dockerignore.", "Lệnh build và kết quả do người học cung cấp, không phải xác minh của server."],
             ["Chọn image cho đúng runtime của ứng dụng.", "Tách file cần COPY và loại .env bằng .dockerignore.",
              "Kiểm tra WORKDIR, USER và CMD; dùng tag phiên bản khi build, không dùng latest làm bằng chứng release."]),
        ]),
        ("Cấu hình và chạy local", "Tách cấu hình khỏi image và tạo dịch vụ thực hành cô lập.", [
            ("deploy-runtime-config", "Tách cấu hình và secret",
             "Liệt kê biến cấu hình, tạo .env.example chỉ có tên và giá trị mẫu không nhạy cảm. "
             "Mô tả cách cấp secret lúc chạy và bảo đảm .env không được commit hoặc COPY vào image. "
             "Không dán API key, mật khẩu hoặc token thật vào bài nộp.",
             ".env.example đã loại secret, quy tắc .gitignore/.dockerignore và hướng dẫn cấp cấu hình runtime.",
             "runtime_config", ["Tên biến và placeholder.", "Cách loại .env khỏi Git/image và cấp secret runtime."],
             ["Chỉ dùng placeholder trong bài nộp.", "Phân biệt config công khai và secret.",
              "Nêu biến nào bắt buộc, nguồn cấp lúc chạy và cách kiểm tra thiếu cấu hình mà không in giá trị secret."]),
            ("deploy-compose", "Khởi chạy ứng dụng bằng Compose",
             "Tạo compose.yaml sử dụng image đã build và tag cụ thể. Bind cổng thực hành vào 127.0.0.1, "
             "cấp biến môi trường lúc chạy, mount volume nếu ứng dụng cần dữ liệu bền vững. "
             "Không dùng privileged, host network hoặc Docker socket. Tự chạy trên máy bạn; hệ thống không thực thi cấu hình.",
             "compose.yaml cùng lệnh docker compose config và docker compose up -d, đã bỏ dữ liệu nhạy cảm.",
             "compose", ["Service, image tag và mapping cổng localhost.", "Cấu hình runtime và volume nếu cần."],
             ["Bắt đầu với một service cho ứng dụng.", "Map 127.0.0.1:HOST_PORT:APP_PORT để chỉ truy cập local.",
              "Kiểm tra compose config, khởi động rồi xem docker compose ps; trạng thái running chưa chứng minh healthy."]),
        ]),
        ("Kiểm tra và quan sát", "Kiểm tra phản hồi ứng dụng, log và dữ liệu sau restart.", [
            ("deploy-healthcheck", "Kiểm tra health và restart",
             "Ghi lệnh curl đến localhost, mã HTTP/kết quả mong đợi và kết quả thực tế đã loại secret. "
             "Mô tả healthcheck, xem logs và thực hiện restart trong môi trường riêng. Nếu có dữ liệu bền vững, "
             "ghi cách kiểm tra dữ liệu vẫn tồn tại. Log người học nộp chỉ là bằng chứng tự cung cấp.",
             "Runbook healthcheck có lệnh, expected, observed, logs, restart và after_restart; ghi rõ khi chưa chạy.",
             "healthcheck", ["Lệnh kiểm tra cùng expected/observed.", "Lệnh logs/restart và kiểm tra lại sau restart."],
             ["Dùng đường dẫn health đã chọn ở mốc đầu.", "Phân biệt connection refused, HTTP lỗi và HTTP thành công.",
              "Ghi thời điểm thử, lệnh curl, expected và observed; không thay lỗi thực tế bằng kết quả mong muốn."]),
        ]),
        ("Nâng phiên bản và quay lui", "Chuẩn bị release mới và rollback có thể lặp lại.", [
            ("deploy-rollback", "Diễn tập release và rollback",
             "Đặt hai image tag old/new cố định, ghi lệnh cập nhật service và healthcheck sau deploy. "
             "Định nghĩa điều kiện rollback và lệnh quay lại tag cũ, sau đó kiểm tra lại. "
             "Nêu cách bảo toàn dữ liệu và giới hạn tương thích schema. Chỉ diễn tập local, không tự deploy production.",
             "Runbook release/rollback có old_image, new_image, deploy, verify, rollback_trigger, rollback và data_safety.",
             "rollback", ["Hai tag khác nhau và bước cập nhật.", "Điều kiện quay lui, lệnh rollback và kiểm tra dữ liệu sau đó."],
             ["Giữ lại image phiên bản trước khi thay mới.", "Định nghĩa tiêu chí lỗi dựa trên health và hành vi ứng dụng.",
              "Quay lại tag cũ rồi kiểm tra; image rollback không tự khôi phục migration database."]),
        ]),
    ]
    return [MilestoneSpec(position=i, title=title, outcome=outcome,
                          tasks=[_task(*task, level) for task in entries])
            for i, (title, outcome, entries) in enumerate(specs, 1)]
