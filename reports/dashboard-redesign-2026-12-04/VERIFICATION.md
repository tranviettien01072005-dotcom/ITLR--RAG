# Dashboard redesign verification

Ngày kiểm tra 2026-12-04. Phạm vi `/dashboard`, Express + EJS và presentation assets.

## Thiết kế

Workspace học CNTT với sidebar xanh mực, nền xám lạnh và teal. Inter variable tự host
hỗ trợ tiếng Việt. Ưu tiên khóa tiếp theo và danh sách đã lưu. Thống kê tính từ enrollment,
không thêm chỉ số hoạt động giả. Endpoint và logic backend giữ nguyên.

## Kiểm tra chạy thật

- `cd web && npm run typecheck && npm run lint && npm run build && npm test` PASS.
  Vitest 166 test / 32 file, line coverage 52,41%. Vite cảnh báo cấu hình CommonJS/ESM
  cho loader tương lai và PDF fixtures ghi warning indexing, suite hoàn tất exit 0.
- Google Chrome headless thật qua Playwright. Express bản build tại localhost:13000,
  PostgreSQL disposable tại loopback:15439. Login/register thật, cookie và CSRF thật.
  PostgreSQL embedded bản 19.0 do package thử nghiệm cung cấp. Công cụ browser/PG và
  credentials thử nghiệm nằm ngoài repo trong `/tmp/itlr-dashboard-browser`.
- Thành công recommendations dùng HTTP fixture trên loopback:18009 với nội dung synthetic.
  Nhánh lỗi dùng process Express thứ hai trỏ recommender đến cổng đóng, kiểm tra thông báo
  và link tìm kiếm. Backend FastAPI/model thật chưa được chạy cho nhiệm vụ UI này.
- Viewport 320, 390, 768, 900, 901, 1024, 1440px không tràn ngang.
- Menu mobile đóng/mở được. Menu desktop hiển thị sau resize.
- Lưu recommendation ghi enrollment, reload tăng số khóa 3 → 4. Xóa với confirm ghi DB,
  reload giảm 4 → 3. Handler và payload hiện hành được dùng lại.
- Tài khoản mới hiển thị thư viện rỗng. Reduced motion cho animation-name `none`.
- Sau chỉnh sửa, Chrome không ghi console error/pageerror trên các trạng thái đã thử.
- Review ảnh đầu phát hiện inherited `.card { flex-direction: column }` và màu heading
  tối trên hero. Sau scope override, computed direction là `row`, chiều cao hàng 111px,
  hero heading `rgb(255,255,255)`. Background aurora cũ được tắt trên dashboard.
- `git diff --check` PASS. Python suite chưa chạy, mã Python giữ nguyên trong phạm vi UI.

## Ảnh chụp

Dữ liệu trong ảnh là fixture synthetic, phục vụ kiểm tra giao diện.

- [Desktop 1440px](desktop.png)
- [Mobile 390px](mobile.png)
- [Thư viện rỗng](empty.png)
- [Gợi ý lỗi](error.png)

Các ảnh được chụp ở các thời điểm thử khác nhau nên số enrollment có thể khác nhau.
Production verdict và các benchmark lịch sử tiếp tục được ghi tại certification hiện hành.
