# Trợ lý và lộ trình học — thiết kế triển khai

Yêu cầu hiện hành cho phép tự triển khai nâng cấp. Giữ Express/PostgreSQL quản lý hồ sơ và tiến độ, Python quản lý inference. Không đổi các quality gate retrieval/citation.

1. Diagnostic v2: 6 tình huống/mảng Python, Web, DevOps; 2 câu/kỹ năng. Có lựa chọn chưa biết. Đáp án và cách chấm ở server; trả giải thích sau khi nộp. Kết quả là gợi ý, không chứng nhận năng lực. Legacy 3 câu vẫn có contract riêng; không diễn giải lại điểm cũ như v2.
2. Lưu version/answers trong survey JSONB hiện có, giữ score chuẩn hóa 0–3 để tương thích Journey/Python. Giao diện hiển thị số đúng/6 và kỹ năng cần bổ sung. Giữ progress và bài nộp cũ.
3. Lộ trình giữ tiên quyết và nguồn thật; bổ sung bài thực hành, sản phẩm nộp và thời gian, ưu tiên kỹ năng còn yếu. Đổi track hiển thị đúng track đã chọn.
4. Trợ lý: hướng dẫn theo ý định, làm rõ mục tiêu thiếu dữ kiện, giữ provenance/abstention. UI có lối vào giải thích, gỡ lỗi và lộ trình, không tự gửi câu hỏi.
5. RED→GREEN tests cho core/routes; typecheck/lint/build; full regression; browser thật PostgreSQL/FastAPI, kiểm assessment→reload→roadmap→assistant, cả Journey quiz v2 và bảo toàn dữ liệu.
