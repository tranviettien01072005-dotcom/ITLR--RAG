# Thay Laya bằng Typesafe Jev

- Người dùng yêu cầu thay model decision, cấp quyền dùng Typesafe API key; DeepSeek generation giữ nguyên vai trò.
- Đọc OpenAPI và docs Choice chính thức ngày 2026-12-07. Probe account/auth HTTP200, model cố định jev-1.14.0 gọi được. Không coi alias jev-latest là pin, không giả checksum model hosted.
- Serving dùng seam itlr/decision hiện có; không thêm SDK/service. Giữ 350ms total deadline, semaphore1, bounded cache, circuit, deterministic fallback, security rules/rubric. Không chuyển toàn bộ chat/history/evidence cho decision; chỉ query cần route và input bound12000 ký tự.
- Runtime nhận TYPESAFE_API_KEY qua env; file local var/run/typesafe.env bị ignore và mode0600, thư mục0700. Không bundle image.
- Archive Laya client/contracts/runtime và deployment dưới eval/legacy_laya để tái lập bằng chứng/tests cũ. Các test Laya chỉ đổi import sang archive, giữ nguyên assertions. Serving không import archive.
- Policy Jev riêng: shadow, thresholds rỗng, temperature1, serving_approved=false. Held-out benchmark dùng cùng frozen dataset/checksum, labels AI/synthetic. Không tự bật assist hoặc điều chỉnh threshold từ holdout.
- Client tests gồm schema/pin/auth/redirects/timeout/queue/cache/circuit, secret-safe logs và gzip response thật. Kiểm chứng offline đầy đủ và API/SSE/browser trên stack cô lập; riêng paid smoke/holdout bằng synthetic public queries.
