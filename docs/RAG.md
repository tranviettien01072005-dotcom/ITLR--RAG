# RAG: truy hồi, sinh văn bản và citation

Tài liệu chuẩn cho pipeline RAG. Trạng thái hiện tại: [PROJECT_MEMORY](PROJECT_MEMORY.md);
benchmark lịch sử: [certification §11–§12](../reports/FINAL_E2E_CERTIFICATION.md).
Quyết định liên quan: [ADR-010](decisions/ADR-010-shared-retrieval-and-atomic-state.md),
[ADR-012](decisions/ADR-012-calibrated-search-and-stream-completion.md),
[ADR-013](decisions/ADR-013-evidence-excerpt-budget.md).

## 1. Thành phần

Khi tìm tài liệu bằng một bí danh glossary độc lập, engine kiểm tên chuẩn có
trong danh sách topic của khái niệm hay không. Nếu có, truy vấn gửi tới E5/BM25
dùng tên chuẩn kèm `tutorial`. Ví dụ `Python` và `py` cùng tìm tài liệu về Python.
Nếu topic chỉ mô tả lĩnh vực, engine giữ phần mở rộng đó để phân biệt tên chung
như `Token`. Câu hỏi cụ thể tiếp tục đi qua bước chuẩn hóa truy vấn thông thường.

| Tầng | Hiện thực | Vai trò |
|---|---|---|
| Embedding | `intfloat/multilingual-e5-base` 768d, preset `query: ` cho query | vector dense, cosine qua inner product đã chuẩn hóa |
| Vector store | Qdrant với cosine exact | truy hồi dense theo phiên bản |
| Lexical | Okapi BM25 (`k1=1.4`, `b=0.75`) trên `tokenize()` của recommender | bắt khớp từ khóa/identifier |
| Fusion | Reciprocal Rank Fusion, hằng số `60` | gộp dense + sparse không cần chuẩn hóa score |
| Rerank | `CrossEncoder` (`BAAI/bge-reranker-base`, commit `2cfc18c9415c912f9d8155881c133215df768a70`), Qdrant mặc định tắt | xếp lại ứng viên theo cặp truy vấn và đoạn |
| Generation | `llm_client` (Ollama hoặc cloud theo cấu hình) | chọn chunk / sinh text; template không gọi provider |
| Binding | engine | dựng câu trả lời nguyên văn từ excerpt đã lưu |

## 2. Offline: ingest → chunk → build

1. Nguồn: snapshot curated ([dữ liệu/provenance](../data/README.md)) hoặc crawler có
   robots/rate limit và kiểm giấy phép từng domain. Metadata lưu `crawl_license`,
   `crawl_hash`, `source_fetched_at`; `full_text_allowed`/`listing_is_complete` phải là boolean.
2. Chunking theo mục Markdown nếu có, giữ nguyên đoạn nguồn và code trong fence.
   Thêm tiêu đề/mục vào văn bản cho embedding, BM25 và reranker. Lưu URL và loại bằng
   chứng cùng chunk. `chunk_id = "<item_id>:<chunk_idx>"` là định danh trích dẫn trong release.
3. Embeddings + BM25: lưu `chunk_embeddings.pkl`, `chunk_meta.pkl` và
   `EMBEDDINGS_MANIFEST.json` (model, số chiều, prefix và định danh bộ trọng số).
   Preset E5-base ghim commit `d128750597153bb5987e10b1c3493a34e5a4502a`.
   Builder ghi commit đã resolve từ Hub hoặc SHA-256 của thư mục model local.
   Engine dùng định danh này khi mở release. Với artifact cũ thiếu định danh,
   engine ghi cảnh báo và dùng tên model đã lưu.
   TF-IDF luôn cần từ vựng cho trường `full`. Nếu tiêu đề hoặc chủ đề chỉ còn từ bị
   lọc, builder ghi warning và bỏ riêng trường đó. Tất cả item vẫn phải qua probe.
4. Probe: kiểm số hàng/cột, NaN, norm, ID trùng, self-retrieval TF-IDF và nạp engine trong
   subprocess và ghi `MANIFEST.json`. Build nạp và thử collection sau khi
   manifest đã chốt, trước khi activate.
5. Activate: pointer `CURRENT.json` nguyên tử; engine chỉ đổi sau `/admin/reload` thành công.

Build lệnh: [DEPLOY §Build, probe, activate](../deploy/DEPLOY.md#build-probe-activate).

## 3. Online: đường search

`POST /api/search` → `RetrievalService.search`:

1. Encode query (thêm `query: ` nếu preset E5) → vector 768d, chuẩn hóa L2.
2. Qdrant truy vấn cosine exact trên các chunk thuộc item đủ điều kiện. Lọc theo ngưỡng
   cosine `min_pct` (mặc định **84**) trước khi chọn top-k. Điểm bằng nhau được xử lý theo thứ tự hàng.
3. BM25 trên cùng tập được lọc, chạy song song với truy vấn Qdrant.
4. Mỗi nhánh cộng `1 / (60 + rank)` cho cùng đơn vị xếp hạng. Khi tìm tài nguyên,
   đơn vị là `item_id`, kể cả khi BM25 và E5 chọn hai đoạn khác nhau của cùng tài nguyên.
   Đoạn đại diện là đoạn có thứ hạng nhánh cao nhất; nếu hòa, dùng thứ tự trong index.
   Khi lấy bằng chứng chat, đơn vị vẫn là từng chunk.
5. Tối đa 32 ứng viên vào reranker, trả tối đa 8 kết quả theo mặc định. Nếu
   cross-encoder gặp lỗi thực thi hoặc timeout, giữ thứ tự RRF đã qua ngưỡng cosine.
   Điểm không hữu hạn hoặc sai kích thước vẫn gây lỗi kiểm tra contract.
6. Khi còn thiếu kết quả, search dùng vector danh mục để tìm thêm item đạt cùng ngưỡng.
   Builder V2 encode tiêu đề, chủ đề, nền tảng, danh mục và tối đa 320 ký tự mô tả.
   Kết quả hiển thị phần tiêu đề/chủ đề như trước, có `chunk_id=null` và
   `evidence_kind=catalog_metadata`. Chat chỉ lấy bằng chứng từ chunk nguồn.

Kết quả từng query, trần recall tại cosine 0,84 và đối chứng BGE trên CPU ở [báo cáo 07/12/2026](../reports/engineering-20261207/rag/RESULTS.md).

## 4. Online: đường chat

```mermaid
sequenceDiagram
    participant U as User
    participant W as Web
    participant A as API
    participant E as Engine
    participant M as Model
    U->>W: POST /api/chat/stream
    W->>A: SSE request (1 worker)
    A->>E: achat_stream(message, history)
    E->>E: intent / off-topic gate
    alt off-topic
        E-->>A: template final
    else có truy hồi
        E->>E: retrieve chunk (Qdrant + BM25 + RRF)
        E->>M: prompt chọn chunk (JSON enum)
        M-->>E: danh sách chunk_id hoặc []
        E->>E: bind quote nguyên văn + validate citation
        E-->>A: sources, meta, final, done
    end
    A-->>W: data: {...} frames
    W-->>U: render
```

- **Off-topic gate** và intent chạy trước khi gọi model; câu ngoài phạm vi trả template, không
  tốn inference.
- **Chọn bằng chứng**: prompt liệt kê mọi chunk ứng viên (title, URL, excerpt); model trả
  **chỉ JSON array chunk ID** theo schema; câu trả lời không được model tự viết.
- **Binding**: engine dựng quote từ `excerpt` đã lưu, thêm `[item_id:…] [chunk_id:…]`; nội dung
  hiển thị vì vậy byte-verbatim với nguồn đã truy hồi.
- **Citation validation**: id phải nằm trong sources đã truy hồi, chunk id phải đúng
  `<item_id>:<idx>`, không malformed. `status=valid` + `evidence_binding=verbatim` là điều kiện
  của "accepted"; `semantic_grounding` luôn `not_verified`.
- **Refusal**: model trả `[]` hoặc bind thất bại → `insufficient_evidence` với
  `generation_error=no_selected_evidence`; không thay bằng câu trả lời suy đoán.

## 5. Provider và chế độ

| Cấu hình | Provider | Ghi chú |
|---|---|---|
| không ép local + `DEEPSEEK_API_KEY` | DeepSeek (`DEEPSEEK_MODEL`) | ưu tiên trước OpenAI; cần quyền gọi trả phí |
| không ép local, không DeepSeek key + `OPENAI_API_KEY` | OpenAI-compatible | model/base URL override qua env |
| `ITLR_LLM_LOCAL_ONLY=1` | Ollama local bắt buộc | bỏ qua DeepSeek/OpenAI key; không failover cloud |
| `USE_OLLAMA=1` | Ollama local (`OLLAMA_MODEL`, mặc định `qwen2.5:3b`) | ép local; timeout qua `OLLAMA_TIMEOUT` |
| không ép local + `USE_OLLAMA=0` + không key | template/extractive | không gọi provider; giữ đúng nhãn mode |

Các file env mẫu chọn local-only; code không mặc định có cloud key.
Provider được chọn lúc bắt đầu request; lỗi provider không tự failover sang cloud khác.
`llm_client` raise `LLMError` khi hết retry; adapter log rồi trả template/error final.

## 6. Fallback và lỗi

| Tình huống | Hành vi |
|---|---|
| Thiếu artifacts/model | `/health` 503; không phục vụ retrieval giả |
| Qdrant mất khả dụng | `/ready` và search trả 503, `/live` vẫn 200 |
| CF thiếu `cf_model.pkl` | personas/for-you 503; search/chat không ảnh hưởng |
| Provider timeout/lỗi | final `generation_mode=insufficient_evidence` hoặc `error`, SSE `done` vẫn gửi |
| Citation không hợp lệ | câu trả lời không được accepted; không sửa id để "hợp lệ hóa" |
| Client disconnect | async transport đóng socket upstream, không sinh final thành công |
| Reranker lỗi | timeout/lỗi runtime giữ thứ tự RRF. Sai số lượng điểm hoặc điểm không hữu hạn làm phép kiểm contract thất bại |

## 7. Ngân sách prompt và latency

- `ITLR_EVIDENCE_EXCERPT_CHAR_BUDGET` giới hạn **prompt view** mỗi chunk (không cắt quote
  hiển thị). Mặc định `None` (đầy đủ); invalid/0 rơi về `None`.
- Đo lịch sử 2026-10-31 trên prompt (4893 chars, 5 chunk, 1387 token) với Qwen2.5:3b CPU-only:
  prefill cold **40–51s** (27–34,5 tok/s), cache hit 0,14s. Nén 800 chars: 11/12 accepted
  nhưng mất `positive-12`; 500 chars: 10/12. Vì vậy default giữ `None`.
- **SLO 45s không đạt** trên hardware này; cần prefill ≥65–70 tok/s (CPU mới/GPU) và chạy lại
  frozen + cold/warm. Không nới SLO, không hạ model để hợp thức hóa PASS.

## 8. Tham số điều chỉnh

| Biến / tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `min_pct` (API) | `84` | ngưỡng cosine tối thiểu, 0–100 |
| `top_k` / `candidate_k` | `8` / `32` | số kết quả trả về / số candidate sau RRF |
| `DISABLE_RERANKER` | Qdrant: tắt nếu không đặt | `0` hoặc `false` yêu cầu nạp CrossEncoder |
| `EMBEDDING_MODEL` | preset e5-base | đổi model phải rebuild artifacts |
| `ITLR_EVIDENCE_EXCERPT_CHAR_BUDGET` | `None` | giới hạn prompt view; xem ADR-013 |
| `OLLAMA_TIMEOUT` | theo env; nếu thiếu dùng timeout client | giới hạn generation; giá trị hữu hạn dương, không phải SLO |

## 9. Giới hạn

- Citation đúng id/verbatim **không** chứng minh entailment; human faithfulness `null`.
- Snapshot curated và số lượng hiện tại xem [data/README.md](../data/README.md); catalog legacy là synthetic.
  Index đang phục vụ chỉ đổi sau khi rebuild/probe/reload, không tự cập nhật theo file snapshot.
- Multi-hop và câu hỏi tiếng Việt phức tạp chưa được đánh giá đủ; bộ bổ sung 20 case
  (hard negative, multi-hop, injection) đã có nhưng chưa có người chấm.
- System prompt yêu cầu coi nguồn là dữ liệu; đây không phải bằng chứng chống mọi prompt
  injection. Chưa có red-team độc lập.
