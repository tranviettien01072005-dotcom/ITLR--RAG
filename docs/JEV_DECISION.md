# Typesafe Jev cho định tuyến câu hỏi

Module `itlr/decision/` gọi API Typesafe Jev khi bật định tuyến bằng model.
Jev phân loại ý định; retrieval, generation, kiểm citation, quyền truy cập và rubric
vẫn do các thành phần hiện có đảm nhiệm. Model phục vụ được pin theo tên phiên bản
`jev-1.14.0`. Không dùng `jev-latest` như một pin bất biến.

## Contract và nguồn chính thức

- `POST https://api.typesafe.ai/v1/systemone`, Bearer authentication.
- Request gồm `model`, `state`, `questions`; intent là câu hỏi `choice` với bộ nhãn
  được định nghĩa trong `contracts.py`.
- Response có `model`, `answers.intent` (`choice`, `confidence`, `probabilities`) và
  `usage`. Kiểm phiên bản model, nhãn, xác suất hữu hạn, tổng xác suất, argmax và số
  token trước khi sử dụng.
- `GET /v1/models` kiểm authentication/catalog; danh sách có thể chỉ hiển thị alias.
  Probe catalog không chứng minh checkpoint integrity; mỗi inference kiểm tên model.
- API không công bố checkpoint digest, `state_truncated` hay `eval_duration`.
  Không tạo giả các giá trị này. Input được giới hạn tại client; đây không phải
  xác nhận từ server rằng nội dung không bị cắt.

Nguồn: [OpenAPI](https://api.typesafe.ai/openapi.json),
[Choice](https://docs.typesafe.ai/primitives/choice),
[Confidence](https://docs.typesafe.ai/confidence),
[Quick start](https://docs.typesafe.ai/introduction/quickstart).

## Chế độ hoạt động

| Mode | Hành vi |
|---|---|
| `off` | Không tạo client, không gọi Typesafe |
| `shadow` | Thu quyết định để đo; không thay đổi định tuyến phục vụ |
| `assist` | Chỉ áp dụng nhãn được policy chấp nhận và đủ slot; cần policy Jev đã được đánh giá |

`configs/jev_decision_calibration.json` là policy riêng cho Jev. Cấu hình khởi tạo
có `serving_approved=false`, thresholds rỗng và temperature 1: chưa hiệu chỉnh, chỉ
đủ cho shadow. Thay cờ cấu hình không
thay thế bằng chứng held-out; không tinh chỉnh ngưỡng theo holdout để thông qua gate.

Đường chat vẫn ưu tiên luật và kiểm bảo mật hiện có. Timeout, lỗi HTTP/schema,
model không khớp, queue bận hoặc circuit mở trả về baseline. Client giới hạn một
inference đồng thời, admission wait và tổng deadline; không retry inline. Timeout
HTTP không chứng minh inference bên provider đã dừng hoặc không phát sinh phí.
Client khởi tạo TLS context lúc tạo client. Lifespan kiểm endpoint models trước
khi phục vụ. Mỗi lần inference vẫn có deadline riêng cho admission, HTTP và parse.

## Chạy trên server

Đây là API hosted, có thể phát sinh phí. Chỉ bật khi đã có ủy quyền và ngân sách phù
hợp. Không dùng khóa DeepSeek cho Typesafe; không đưa khóa Typesafe vào Web/client,
source, log hay reports.

Đặt riêng `TYPESAFE_API_KEY` trong `var/run/typesafe.env` của môi trường local được
ủy quyền; thư mục này bị Git ignore. File cần quyền `0600`, thư mục nên là `0700`.
Không chép file credential vào image hoặc artifacts. Dùng secret manager/env injection
của môi trường đích khi triển khai.

Từ repository root, với file credential do người vận hành tạo và kiểm soát:

```bash
chmod 700 var/run
chmod 600 var/run/typesafe.env
set -a
. ./var/run/typesafe.env
set +a
export ITLR_DECISION_MODE=shadow
export ITLR_DECISION_URL=https://api.typesafe.ai
export ITLR_DECISION_MODEL=jev-1.14.0
export ITLR_DECISION_CALIBRATION=configs/jev_decision_calibration.json
export ITLR_DECISION_TIMEOUT_MS=350
```

Khởi động FastAPI bằng lệnh vận hành hiện có trong cùng môi trường. Python không tự
đọc `.env`; sửa file mà không export/inject vào process và restart sẽ không đổi cấu
hình. Giữ các env khác của backend, bao gồm provider generation nếu đang sử dụng.
Gỡ các env Laya cũ `ITLR_DECISION_DIGEST` và `ITLR_DECISION_API_KEY`; key hiện tại là
`TYPESAFE_API_KEY`. Origin được giới hạn về HTTPS chính thức để tránh gửi credential
sang host khác. Không bật các header long-context/images cho phân loại intent.

## Kiểm chứng và rollback

Để đo trên luồng chat, chạy `python -m eval.compare_chat_decisions --mode off
--routing-split D --out /tmp/jev-off.json` trong môi trường có release và Qdrant.
Chọn `shadow --allow-paid` khi được phép gọi provider. Harness chạy cùng câu và
lịch sử qua `Engine.chat` hai lần, lần đầu ở off. Báo cáo ghi intent cuối, p95,
số lần tới Jev, số trả về, số qua policy và slot, số thực sự kích hoạt cùng số
family độc lập. Nhãn gần hòa được parser dung sai khi đọc phản hồi. Policy từ chối
`choice_not_top` nếu nhãn trả về có xác suất thấp hơn nhãn đứng đầu.

Chọn ngưỡng ở C, khóa policy trước khi đánh giá H. Cả ba split C/D/H có nhãn
tổng hợp. Shadow trên H ngày 07/12 với policy thử từ C cho 28 phản hồi trong 31
lượt tới Jev. Ba ca vượt policy và đủ slot đều là biến thể cùng family debug
Django. Cả 53 intent cuối khớp off. Bằng chứng này chưa đủ để phê duyệt assist.

Smoke shadow trên fixture công khai ngày 07/12/2026 hết deadline ở 350 ms.
Một lượt chẩn đoán với ngân sách 2.000 ms nhận nhãn `definition` sau 385 ms.
Policy phục vụ vẫn giữ `serving_approved=false`.

Unit/fault tests phải unset `TYPESAFE_API_KEY`, `DEEPSEEK_API_KEY` và
`OPENAI_API_KEY`; dùng transport fixture, không gọi provider thật. Đánh giá provider
thật là phép chạy riêng có ủy quyền, dataset đóng băng và ghi provenance/usage/
latency. Smoke HTTP 200 chỉ chứng minh kết nối và schema tại thời điểm đo; không
chứng minh chất lượng, SLO hay production readiness.

Chuyển `ITLR_DECISION_MODE=off` và restart FastAPI để ngừng gọi Jev, giữ fallback
baseline. Không cần chạy sidecar, migration hay sửa database. Code/evidence Laya
còn tại `eval/legacy_laya/` và báo cáo lịch sử, không được import bởi serving.
