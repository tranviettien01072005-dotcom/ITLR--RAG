# Dữ liệu và quyền sử dụng

**ITLR–RAG | Intelligent IT Learning Platform** giữ riêng snapshot tài liệu thật, catalog legacy synthetic và dữ liệu đánh giá. Nguồn nhãn quyết định phạm vi có thể kết luận; kích thước snapshot không đại diện cho số tài nguyên đang phục vụ.

## Snapshot curated

[curated_resources.jsonl](curated_resources.jsonl) có **283 tài nguyên** (275 EN, 8 VI)
ở lần kiểm inventory file ngày **2026-12-07**; [allowlist curated](../configs/curated.resources.json)
liệt kê 294 URL từ các nguồn có attribution bên dưới.
Đây là số hàng tĩnh trong checkout, không phải lần crawl, import hay API reload mới.
Mốc 263 trong [báo cáo 2026-12-04](../reports/corpus-expansion-2026-12-04/VERIFICATION.md)
được giữ theo thời điểm đo. Snapshot thật không phải synthetic hoặc ground truth đã được
người dùng gán nhãn.

Mỗi hàng giữ URL gốc, tác giả/license, văn bản nguồn, thời điểm thu thập và `crawl_hash` SHA256 nguồn. `snapshot_text_sha256` kiểm tra văn bản chuẩn hóa đã lưu; khoảng trắng cuối có thể khác bytes nguồn ban đầu. Nội dung được trích xuất từ HTML, loại navigation và giới hạn **12.000 ký tự**; không sinh văn bản bằng LLM. Không tự tạo ngày xuất bản khi nguồn không có.

## Attribution và giấy phép bên thứ ba

| Nguồn | Attribution và điều kiện được giữ |
|---|---|
| Python documentation | © Python Software Foundation; PSF License Version 2; [giấy phép nguồn](https://docs.python.org/3/license.html) |
| MDN documentation | Mozilla Contributors; CC-BY-SA 2.5 hoặc mới hơn; văn bản MDN tái sử dụng tiếp tục theo giấy phép đó; [attribution và license](https://developer.mozilla.org/en-US/docs/MDN/Writing_guidelines/Attrib_copyright_license) |
| Docker documentation | Docker documentation contributors; Apache License 2.0; [giấy phép nguồn](https://github.com/docker/docs/blob/main/LICENSE) |
| PostgreSQL documentation | PostgreSQL Global Development Group; PostgreSQL License; [bản lưu](licenses/PostgreSQL-license.html) |
| FastAPI documentation | Sebastián Ramírez; MIT áp dụng cho nguồn FastAPI; [bản lưu](licenses/FastAPI-MIT.txt) |
| OWASP Cheat Sheets | OWASP Cheat Sheet Series contributors; CC-BY-SA 4.0; [bản lưu](licenses/OWASP-CC-BY-SA-4.0.txt) |
| Kubernetes documentation (EN/VI) | Kubernetes documentation contributors; CC-BY 4.0; [bản lưu](licenses/Kubernetes-CC-BY-4.0.txt) |
| GitHub Actions documentation | GitHub Docs contributors; CC-BY 4.0; [bản lưu](licenses/GitHub-Docs-CC-BY-4.0.txt) |
| GitLab CI/CD documentation | GitLab Docs contributors; CC-BY-SA 4.0; [license](https://docs.gitlab.com/development/documentation/styleguide/) |
| scikit-learn documentation | scikit-learn developers; BSD-3-Clause; [bản lưu](licenses/scikit-learn-BSD-3-Clause.txt) |
| PyTorch tutorials | PyTorch contributors; BSD-3-Clause; [bản lưu](licenses/PyTorch-BSD-3-Clause.txt) |

Bản sao license nằm trong [licenses/](licenses/). URL nguồn gốc được giữ ở từng tài nguyên. Quyền sử dụng của dữ liệu áp dụng theo từng hàng, tách khỏi mã ứng dụng; không suy ra toàn repository mang MIT hoặc một giấy phép duy nhất. Điều kiện crawl mới phải được kiểm tra riêng theo [ADR-006](../docs/decisions/ADR-006-data-sources-licensing.md).

## Khôi phục và cập nhật

Snapshot dùng cho bootstrap offline có thể tái lập. Các lệnh sau ghi SQLite/catalog/artifacts; chạy trên môi trường đã chọn, không dùng như bước kiểm tra chỉ đọc:

```bash
.venv/bin/python scripts/import_curated_snapshot.py
.venv/bin/python scripts/build_all_v2.py --real-only --no-activate
```

Builder cần E5 cache, hoặc `--online` khi chủ động cho phép tải model. Sau probe, quyết định activate/reload theo [deployment](../deploy/DEPLOY.md), và đồng bộ identity bằng release coordinator. Snapshot đóng gói là file thường trong Git; hai alias runtime nằm trong `var/data`. Web `npm run seed` dùng cho bootstrap, `npm run sync` đồng bộ catalog vào database đã cấu hình. Không xóa volume/database để cập nhật.

Thu thập mới phải giới hạn nguồn và số lượng, lưu timestamp/hash/license cùng báo cáo lượt chạy. Rolling feed không phải inventory đầy đủ; vắng khỏi feed không chứng minh tài liệu đã bị xóa.

## Synthetic và dữ liệu đánh giá

Catalog legacy và các interactions CF/snapshot tương tác mô phỏng là synthetic (generator interactions dùng seed 7). Chúng phục vụ tái lập nghiên cứu và minh họa CF, không đại diện cho hành vi người thật. Builder mặc định chỉ dùng nguồn thật. Thử nghiệm có dữ liệu legacy cần `--include-legacy --no-activate`.

Qrels legacy được sinh từ metadata/rule-based; `--simulate-human` tạo nhãn mô phỏng. Qrels item tự soạn trên snapshot cũng không phải nhãn passage độc lập. Xem [ADR-003](../docs/decisions/ADR-003-synthetic-interactions-policy.md), [ADR-004](../docs/decisions/ADR-004-evaluation-design.md) và [validation](../reports/VALIDATION.md) trước khi diễn giải metric.
