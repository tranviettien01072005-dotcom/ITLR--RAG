# Đồng bộ giao diện workspace — 2026-12-04

## Phạm vi

Yêu cầu tiếp nối sau dashboard redesign. Thay asset riêng dashboard bằng `workspace.css`,
`workspace.js`, `partials/workspace-nav.ejs`. Shared header/footer dùng sidebar và thanh
header chung cho người đã đăng nhập. Giữ navigation tới tất cả khu vực, badge realtime,
CSRF/logout, account link và current-page semantics. Auth/admin có cùng palette/component.
Các endpoint, schema, truy vấn và payload nghiệp vụ tiếp tục dùng code hiện hữu.

Áp dụng qua dashboard, home, search, learning, chat, blog, friends, messages, account,
profile, course. Kiểm tra xác thực login/register/forgot và admin overview/courses/docs/pending.
Các trạng thái có dữ liệu và token reset chưa được kiểm tra đầy đủ từng biến thể.

## Kiểm chứng

- `npm --prefix web run typecheck`, `npm --prefix web run lint`, `npm --prefix web run build`,
  `npm --prefix web test` PASS, 175 test/32 file, line coverage 52,41%. Thêm 9 regression
  cho shared navigation theo từng route và header xác thực.
- Google Chrome thật qua Playwright, Express localhost:3000 và PostgreSQL disposable,
  tiếp nối môi trường dashboard. Gợi ý dùng HTTP fixture synthetic, không gọi paid API.
- 11 route người dùng × 4 viewport 320/390/1024/1440px đều HTTP 200, không tràn ngang,
  sidebar hiện diện. Login/register/forgot mobile không tràn ngang.
- 4 route quản trị × 2 viewport 390/1440px đều HTTP 200, không tràn ngang.
- Login, chuyển trang sidebar, search GET, mobile menu chọn learning, password visibility
  toggle và reduced motion đã thử. Form login, composer và course detail hiển thị.
- Lượt đầu phát hiện Stop idle vẫn hiển thị bởi `.btn-ghost` ghi đè HTML hidden. Thêm
  `.app-theme [hidden]` và kiểm tra lại `isVisible() === false`. Animation cũ đặt delay
  240ms khiến form và nội dung khóa học tạm ẩn, đã bỏ entrance trên các thành phần này.
- Browser cuối không có console error/pageerror trên 11 route và các trang auth đã thử.
- Typecheck ban đầu bắt `import.meta` trong test của dự án CommonJS. Đã dùng
  `createRequire(resolve('package.json'))`, typecheck và suite PASS sau chỉnh sửa.
- Python suite/model thật chưa chạy cho yêu cầu giao diện. Dữ liệu demo là synthetic.
- `git diff --check` PASS. Không commit/push.

## Evidence

- [Browser matrix](browser.json)
- [Tương tác và quản trị](interactions.json)
- [Search desktop](search-desktop.png)
- [Learning desktop](learning-desktop.png)
- [Community desktop](community-desktop.png)
- [Chat mobile](chat-mobile.png)
- [Course mobile](course-mobile.png)
- [Login mobile](login-mobile.png)

Bằng chứng dashboard ban đầu được giữ tại `reports/dashboard-redesign-2026-12-04/`.
