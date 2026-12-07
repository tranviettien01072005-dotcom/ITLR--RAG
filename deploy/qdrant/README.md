# Qdrant cho ITLR–RAG

## Chuyển một release đã qua probe

Với API chạy native, khởi động Qdrant trên loopback và nạp release đã có. Lệnh nạp đọc
artifacts đã kiểm integrity, ghi collection theo hash release, rồi thử truy hồi bằng
engine thật. Nó có thể chạy lại với cùng release. Biến `ITLR_ARTIFACTS_DIR` của API
trỏ tới thư mục gốc artifacts hoặc tới chính release đã nạp.

```bash
docker compose -p itlr-qdrant -f deploy/qdrant/compose.yaml up -d
export ITLR_QDRANT_URL=http://127.0.0.1:6333
export DISABLE_RERANKER=1
python -m scripts.provision_qdrant var/artifacts/versions/<release-id>
```

Khởi động API bằng cấu hình trên và kiểm `/ready`, `/api/search` và chat. Khi rollback
catalog, Qdrant cần collection tương ứng với manifest của release đích. Có thể nạp
lại release đó bằng cùng lệnh provision nếu collection chưa có.

Với [Compose local](../../compose.local.yml), API và release job trong mạng Compose
dùng `http://qdrant:6333`. Với lần chuyển một
release đã có, chạy module provision bằng container API cùng mạng và mount artifacts.
Ví dụ, với cấu hình Compose hiện hành đã được nạp:

```bash
docker compose -f compose.local.yml up -d qdrant
docker compose -f compose.local.yml run --rm --no-deps api python -m scripts.provision_qdrant
```

Các build V2 tự nạp và thử collection trước khi
activate. Job build cần quyền ghi, tiến trình API chỉ đọc. Với máy chủ từ xa, dùng
`ITLR_QDRANT_URL` qua HTTPS và cấp `ITLR_QDRANT_API_KEY` riêng cho từng tiến trình.
Compose local dùng volume riêng và một host. Không chạy `down -v` với volume đang phục vụ.

## Truy hồi và readiness

Collection lưu vector, ID và payload của release. Engine kiểm cấu hình, số lượng,
payload và vector khi nạp. `/ready` dùng lại kết quả kiểm tối đa năm giây khi thành
công và một giây khi thất bại.

Provision mới đánh dấu collection là `pending` cho đến khi index và toàn bộ điểm
được kiểm tra. API từ chối mở collection `pending`. Nếu job dừng giữa chừng, chạy
lại provision cùng release để kiểm điểm đã có và chèn các điểm còn thiếu.
Collection đã sẵn sàng và collection đời cũ được mở ở chế độ đọc. Với collection
đời cũ hỏng hoặc dở dang, dùng release mới để tạo collection mới.

Thu gom artifacts cục bộ độc lập với retention trong Qdrant. Duy trì các collection
của release đang phục vụ, release rollback và release đã provision đang chờ activate.
Theo dõi dung lượng, kiểm kê những collection còn lại trước khi xử lý retention.

BM25 tại ứng dụng giữ tokenizer hiện tại và chạy song song với dense cosine exact
tại Qdrant. RRF dùng hằng số 60. Tập ứng viên mặc định 32. Giữ exact trong giai đoạn
đối chiếu; workload lớn hơn cần đo HNSW, tải đồng thời và chi phí duy trì bản vector
cục bộ phục vụ cổng cosine của BM25.

API tham khảo [Query Points](https://api.qdrant.tech/api-reference/search/query-points),
[Query Point Groups](https://api.qdrant.tech/api-reference/search/query-points-groups)
và [Collection metadata](https://api.qdrant.tech/api-reference/collections/update-collection).
