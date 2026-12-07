# Giao diện học thoải mái

Phạm vi: giao diện chung, dashboard, lộ trình, trợ lý và Journey. Theo ủy quyền tự chủ của người dùng, triển khai trực tiếp; giữ API, auth, tiến độ và hành vi nộp bài.

- Palette: nền #f4f8f7, giấy #ffffff, chữ #203a35, chữ phụ #536b64, hành động #236957, nền chọn #e3f0e9. Focus #385b99.
- Inter đã có sẵn; body 16px, nội dung dài line-height 1.7; không thêm font/CDN.
- Sidebar sáng để giảm khối tối; đường chọn rõ. Dashboard giữ việc học tiếp là hành động chính. Lộ trình có cột câu hỏi đủ rộng và chặng thực hành theo thứ tự. Journey giữ mục tiêu, đầu ra và phản hồi; không ẩn lỗi hay giới hạn review tĩnh.
- Không trang trí bằng số liệu giả/streak, không hiệu ứng liên tục. Vùng bấm lớn, đáp án chọn vừa có radio vừa có đường viền/nền. Mobile không tràn ngang; giữ focus, reduced motion và thông báo lỗi.
- Kiểm chứng: Web tests/typecheck/lint/build; Chrome desktop/mobile trên PostgreSQL + FastAPI + Web cô lập, screenshots và console/network errors. Review hình trước bàn giao.
