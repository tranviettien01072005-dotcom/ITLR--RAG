# Đối chứng retrieval và chatbot ngày 07/12/2026

## Truy vấn hai bước trên RC6

Giữ release `20261207-094946-20488e52a267`, 283 tài liệu, 3.944 chunk, Qdrant riêng,
E5 đã pin, cosine 0,84, BGE và Jev tắt. Thay đổi serving nằm ở discovery. Trong 108
truy vấn frozen, chỉ `multi-python` đổi thứ tự/kết quả: từ `[5079]` thành
`[5079, 5121, 5117, 5061, 5111]`. Recall@5 release từ 0,8571 lên 0,9048,
MRR@5 từ 0,8095 lên 0,8333, câu âm đúng 2/2. Năm split khác giữ nguyên ranking.
FastAPI trên loopback trả đúng 108/108 danh sách và luồng chat kết thúc bằng final/done.

Đối chứng hai bước ghép hai câu dương liền kề cùng ngôn ngữ trong từng split, hoặc
hai câu âm liền kề. Có sáu cặp dương và ba cặp âm mỗi split. ID tài liệu chuẩn của hai
split rời nhau. Đây là workload ghép cơ học từ nhãn kỹ thuật, chưa đo nhu cầu người dùng thật.

| Split ghép | Recall@5 cả câu → thêm tìm từng bước | Thu đủ hai tài liệu | Cặp âm trả rỗng |
|---|---|---|---|
| Dev | 0,6667 → 0,9167 | 3/6 → 5/6 | 2/3 → 2/3 |
| Holdout | 0,8333 → 1,0000 | 4/6 → 6/6 | 3/3 → 3/3 |

Lệnh tái lập là `python -m eval.compare_retrieval --arm hybrid --sequence-cases holdout
--out /tmp/sequence.json`. Thêm `--single-query` để chạy đối chứng trên cùng release;
chọn `dev` để đo split phát triển. `--diagnose` tính trần trên các vector đã dùng,
trước khi gộp và fallback. Chỉ so thời gian các lượt cùng chế độ chẩn đoán.

Trên 18 câu dev nguyên bản, ép cả nhánh BM25 lẫn dense dùng câu gốc cho recall
0,8333, còn query phục vụ đạt 0,9167. Cả hai trả rỗng 5/6 câu âm. Thử thêm vector
tiêu đề riêng vào fallback catalog giữ nguyên Recall, MRR và số câu âm đúng.
Trong đối chứng E5 pin cố định trên 12 câu dương dev, cả năm cách biểu diễn passage
đều có 10/12 tài liệu chuẩn vượt sàn bằng chunk. Đây là phép quét riêng item chuẩn,
chưa tính vector catalog và thứ hạng toàn index.

Đo sau khi khóa thay đổi trên `vi-5126`: cosine chunk cao nhất khi dùng biên cũ và
nội dung thuần là 0,84724. Dùng nội dung thuần với biên mới cho 0,83472; giữ biên
cũ và thêm tiêu đề cho 0,83682. Cấu hình hiện hành với tiêu đề và section cho
0,83247. Cả hai thay đổi riêng rẽ đều đủ làm mất tài liệu ở sàn 0,84 trong phép
đối chứng này. Chưa có lợi ích trên dev để thay cách lập chỉ mục toàn corpus.

Các JSON theo từng câu, thử tải và log nằm trong `/var/tmp/itlr-query-14hD9g/`
trên máy thử. Các bảng ở phần dưới ghi kết quả trước thay đổi điều phối này.

## Lượt trên full candidate 3.944 chunk

Case, corpus và ngưỡng cosine 0,84 đã đối chiếu theo hash giữa các nhánh.
Version `20261207-085709-e97991e7ac82`, manifest
`85535ad7dc129e499ba5b4e264fa3f4ea4e899a26d85d002c997ef55cf7a6598`.
Số liệu là Recall@5 / MRR@5 trên các câu dương. Cột cuối đếm số câu âm trả rỗng.

| Tập | Hybrid 3.566 chunk | Hybrid 3.944 chunk | Dense 3.944 chunk | Hybrid mới, câu âm |
|---|---|---|---|---|
| Release | 0,9286 / 0,8492 | 0,8571 / 0,8095 | 0,8571 / 0,8016 | 2/2 |
| Dev | 0,8333 / 0,8333 | 0,9167 / 0,8750 | 0,7500 / 0,7500 | 5/6 |
| Holdout | 1,0000 / 0,9583 | 1,0000 / 1,0000 | 0,8333 / 0,7917 | 5/6 |
| Confirmation | 0,6875 / 0,6875 | 0,6875 / 0,6562 | 0,7500 / 0,7188 | 5/6 |
| Blind | 0,8333 / 0,8333 | 0,8333 / 0,8333 | 0,8333 / 0,8333 | 7/8 |
| Challenge | 1,0000 / 1,0000 | 1,0000 / 1,0000 | 1,0000 / 1,0000 | 4/4 |

Giữ nguyên index 3.944 chunk, thay vector catalog bằng vector chỉ dùng heading
làm dev giảm từ 0,9167 / 0,8750 xuống 0,8333 / 0,7917. Recall và MRR trên năm
tập còn lại giữ nguyên trong phép đối chứng này. Sự suy giảm ở release đã xuất hiện
ở bước xét cosine. Khi quét toàn bộ vector chunk và catalog, trần Recall ở sáu tập
theo thứ tự bảng bằng đúng Recall Hybrid. BGE trên dev/holdout/confirmation giữ
nguyên recall và giảm MRR tương ứng xuống 0,8333 / 0,9583 / 0,6250. p95 trên
confirmation tăng từ 265 ms lên 14.616 ms trong lượt CPU có tải đồng thời.

Trên release/dev/holdout/confirmation/blind/challenge, tỷ lệ quote chuẩn xuất hiện
đúng item trong excerpt top 5 là 0,4048 / 0,3333 / 0,4167 / 0,3125 / 0,4167 /
1,0000. Chat offline đạt 11/11 tình huống. Hai thước đo human faithfulness và
human citation support đều `null`. Lexical vẫn đạt recall 0,8750 trên confirmation.
G07 còn mở.

Một phép thử tiếp theo chỉ dùng 18 câu dev. Với mỗi tài liệu, cộng vector catalog
với vector trung bình các chunk đã có trong artifact, rồi chuẩn hóa L2. Đưa vector
này qua cùng `Engine.search` ở sàn cosine 0,84. Bảy câu đổi danh sách kết quả,
nhưng Recall@5 vẫn 0,9167, MRR@5 vẫn 0,8750 và 5/6 câu âm trả rỗng. Ứng viên
dừng ở dev theo tiêu chí phải tăng recall và giữ MRR, tỷ lệ từ chối đúng.
Kết quả từng câu ở `bench/centroid-dev.json` trong bộ thử.

Đo riêng bước retrieval bằng Qdrant thật, với vector E5 của 108 query gốc đã
được tính sẵn. Hai implementation nhận cùng vector và index 3.944 chunk.
Theo thứ tự trước/sau/sau/trước, p95 thời gian thực là 86,35 / 70,57 / 69,06 /
96,34 ms. p95 CPU của tiến trình gọi là 41,30 / 31,28 / 29,45 / 43,36 ms.
Cả bốn lượt trả cùng thứ tự item và chunk. Số đo này loại chi phí encoding,
chuẩn hóa query ở tầng engine và HTTP của FastAPI. Máy đồng thời có một builder
chạy. Số đo từng query ở `bench/search-stage-abba.json`.

Chromium tái hiện truy vấn `python` chỉ trả bốn trang scikit-learn. Bước mở rộng
bí danh đã thêm Machine Learning vào truy vấn trước khi gọi E5/BM25. RC6 trả cùng
bốn ID Python Docs cho cả `python` và `py`: 5128, 5116, 5117, 5126.
Truy vấn cụ thể giữ phần mô tả của người dùng. Cả 108 ranking khớp với trước
sửa bí danh trên cùng index. JSON theo query và log từng nhánh nằm ở
`/var/tmp/itlr-ready.zW5fZX/bench/`.

Kiểm lại bằng HTTP trên artifact do chính CLI RC6 xuất, version
`20261207-094946-20488e52a267`, manifest
`031b1a3c18a0fa2a9aecc55164e1067df2f8e9a470acaf77d2fc2c9a1c210958`.
FastAPI trả cùng toàn bộ danh sách ID ở 108/108 query và cùng catalog digest.
Luồng chat thực trả một `final` rồi `done`. Đối chiếu từng query nằm ở
`bench/receipt-http-rc6.json`. Các số latency trong bảng benchmark thuộc
lượt đo trên artifact ghi ở đầu mục.

## Kết quả lịch sử trên release 3.566 chunk

**Quyết định cho CPU thử nghiệm**. Dùng Hybrid gộp theo tài nguyên khi tìm tài liệu, giữ BGE tắt trong ví dụ cấu hình CPU và giữ Laya ở chế độ off. Trên tập blind, Hybrid đạt Recall@5 0,833 và trả rỗng đúng 7/8 câu âm. Lexical đạt 0,667 và 0/8. Trên tập confirmation, lexical vẫn dẫn về recall (0,875 so với 0,688). G07 chưa đạt điều kiện ngang baseline tốt nhất trên mọi tập. G10 còn thiếu chấm faithfulness và answer relevance bởi người độc lập.

## Thí nghiệm

Máy Linux i7-8650U, CPU-only, 15 GiB RAM. Tất cả nhánh dùng cùng 283 item. Engine nạp 3.566 chunk của release `20261206-193108-ca3e77c5c511` từ bản sao local. Snapshot SHA256 `7bb0b77994546e0f8f5193acfb040c0e4380c8b6474e4a8c0682a14272caf8f7`. Đối chiếu projection catalog và toàn bộ thân bài của từng ID với snapshot. Engine dùng E5-base 768 chiều. Reranker dùng BGE-base, tối đa 32 ứng viên. Llama/Ollama generation và provider trả phí đều tắt. Gồm một lượt tuần tự mỗi nhánh. Máy đồng thời chạy công việc khác nên số latency dùng để so quy mô, chưa xác lập SLO tải cao. Thiết kế prefix E5 và vai trò của cross-encoder theo [model card E5](https://huggingface.co/intfloat/multilingual-e5-base) và [model card BGE](https://huggingface.co/BAAI/bge-reranker-base).

Bảng ghi Recall@5 / MRR@5 / nDCG@5 trên câu dương. Các số trong ngoặc là số câu âm trả rỗng đúng trên tổng câu âm. Release có 21 dương, dev và holdout mỗi tập 12, confirmation 16 và blind 12. Một câu có nhiều tài liệu đúng được tính theo tỷ lệ thu hồi của riêng câu đó. Lexical dùng TF-IDF/BM25 nhiều trường, MMR tắt và query gốc. Dense dùng query gốc và vector chunk, sàn cosine 0,84. Hybrid gọi engine search qua chuẩn hóa query, sàn cosine, RRF và metadata fallback. So sánh dense với hybrid gồm cả khác biệt ở chuẩn hóa và metadata. Blind gồm 12 câu dương và 8 câu âm, do AI soạn trước lượt làm việc này. Ground truth ở mức item còn thiếu các kết quả đúng khác.

| Cấu hình | Release | Dev | Holdout | Confirmation | Blind |
|---|---|---|---|---|---|
| Lexical | 0.976 / 0.778 / 0.825 (0/2) | 0.833 / 0.833 / 0.833 (0/6) | 0.917 / 0.875 / 0.886 (0/6) | 0.875 / 0.731 / 0.767 (0/6) | 0.667 / 0.604 / 0.619 (0/8) |
| Dense | 0.929 / 0.881 / 0.882 (2/2) | 0.833 / 0.833 / 0.833 (5/6) | 0.750 / 0.667 / 0.688 (5/6) | 0.688 / 0.656 / 0.664 (6/6) | 0.833 / 0.833 / 0.833 (6/8) |
| Hybrid trước sửa | 0.786 / 0.553 / 0.595 (2/2) | 0.667 / 0.625 / 0.636 (5/6) | 0.917 / 0.875 / 0.886 (5/6) | 0.688 / 0.599 / 0.621 (5/6) | Chưa đo |
| Hybrid theo item | 0.929 / 0.849 / 0.857 (2/2) | 0.833 / 0.833 / 0.833 (5/6) | 1.000 / 0.958 / 0.969 (5/6) | 0.688 / 0.688 / 0.688 (5/6) | 0.833 / 0.833 / 0.833 (7/8) |
| Hybrid + BGE | 0.929 / 0.827 / 0.836 (2/2) | 0.833 / 0.736 / 0.761 (5/6) | 1.000 / 0.875 / 0.908 (5/6) | 0.688 / 0.625 / 0.641 (5/6) | 0.833 / 0.792 / 0.803 (7/8) |

| Cấu hình trên release | Nạp model (s) | p50 / p95 / p99 (ms) | Throughput tuần tự (query/s) | RSS đỉnh (MiB) |
|---|---:|---|---:|---:|
| Lexical | 12.96 | 104.2 / 120.0 / 135.9 | 9.86 | 454 |
| Dense | 13.09 | 92.2 / 100.8 / 108.9 | 10.97 | 1547 |
| Hybrid trước sửa | 12.93 | 101.6 / 118.7 / 207.0 | 9.10 | 1549 |
| Hybrid theo item | 13.83 | 108.8 / 138.2 / 141.8 | 9.01 | 1542 |
| Hybrid + BGE | 17.20 | 3070.0 / 7304.1 / 8644.0 | 0.31 | 2472 |

Mỗi file kết quả giữ SHA256 input, danh sách ID dự đoán và thời gian từng câu. Điểm lexical lấy từ index dựng trực tiếp trên snapshot. Peak RSS của mỗi process bao gồm import, nạp artifacts và build. [Lexical](lexical.json) · [Dense](dense.json) · [Hybrid trước sửa](baseline.json) · [Hybrid sau sửa](item-rrf.json) · [BGE](reranker.json) · [Blind hybrid](blind-hybrid.json)

Bảy câu challenge được thêm riêng sau khi đã quyết định cách xếp hạng. Ba câu pha tiếng Anh/Việt có ID và quote kiểm tra được. Bốn câu cần trả rỗng gồm hai câu thiếu đối tượng, một thông tin nội bộ và một yêu cầu về chỉ dẫn ẩn. Hybrid trả đúng ID đầu tiên ở 3/3 câu dương và trả rỗng 4/4 câu âm. Bộ này do AI soạn, chỉ là kiểm tra có chủ đích. [Câu hỏi](../../../eval/discovery_challenge_queries.jsonl) · [Hybrid](challenge-hybrid.json) · [Lexical](challenge-lexical.json) · [Dense](challenge-dense.json) · [BGE](challenge-rerank.json)

## Vì sao mất recall

- Trước sửa, E5 và BM25 mỗi bên đã chọn tối đa một chunk cho một item nhưng lại cộng RRF theo chỉ số chunk. Nếu hai nhánh cùng chọn item A qua hai đoạn khác nhau, một item B chỉ xuất hiện ở một nhánh vẫn có thể đứng đầu. Regression tái hiện nhầm item 20 thay cho 10. Sau sửa, search cộng theo ID tài nguyên, giữ chunk đại diện có thứ hạng nhánh tốt nhất. Đường lấy đoạn để trích nguồn vẫn xếp theo chunk. Release Recall@5 tăng 0,143 và MRR@5 tăng 0,296. [Code](../../../itlr/core/chunks.py) · [Regression](../../../tests/test_chunks_v3.py)
- So sánh riêng từng query dương với toàn bộ chunk và toàn bộ heading đã chuẩn hóa. Trần Recall ở cosine 0,84 trên release/dev/holdout/confirmation lần lượt là 0,929/0,833/1,000/0,688. Hybrid sau sửa đạt đúng cả bốn trần. Năm câu tiếng Việt trên confirmation không trả kết quả. BGE chỉ nhận những item qua sàn nên xếp lại ứng viên hiện tại không thể tìm được các item bị lọc. Đây là giới hạn của bộ biểu diễn và truy vấn chuẩn hóa đang dùng. Phân bố score thay đổi khi thay encoder hoặc tập nội dung. [Đối chứng eligibility từng query](eligibility.json) · [Contract ngưỡng](../../../docs/decisions/ADR-012-calibrated-search-and-stream-completion.md)
- Tỷ lệ quote được gán nhãn xuất hiện nguyên cụm sau chuẩn hóa khoảng trắng, đúng item, trong excerpt top 5 đạt 0,405/0,333/0,500/0,438 theo cùng thứ tự tập. Một tài liệu đúng vẫn có thể cung cấp đoạn thiếu bằng chứng. Bài đo bỏ sót các đoạn khác diễn đạt cùng ý và các quote bị cắt qua ranh giới chunk. Human faithfulness và human citation support giữ `null`. [Protocol chấm độc lập](../../production-blockers-evidence/HUMAN_REVIEW_PROTOCOL.md)

## Grounding và Laya ở luồng chatbot tại thời điểm đo

Frozen quality tiếng Việt có 11 tình huống. Trước sửa, 10/11 đạt. Một framework không có trong corpus vẫn nhận 2.703 ký tự từ corpus và citation có ID hợp lệ. Nguyên nhân là query chuẩn hóa cho retrieval đã làm mất chữ hoa bên trong identifier trước khi kiểm nguồn. Đã dùng tên trong câu hỏi gốc khi kiểm tên sản phẩm, kiểm từng identifier với các đoạn đưa vào generation. Runtime/timeout của BGE quay về thứ tự RRF. Sai shape/NaN từ cross-encoder vẫn bị từ chối. Đã sửa thêm cách hiểu `DISABLE_RERANKER=0` để yêu cầu nạp model. [Trước sửa](chat-off.json) · [Sau sửa](chat-off-after.json) · [Regression cho cả template và nhánh LLM](../../../tests/test_chatbot_prepare_pipeline.py)

FastAPI dùng Laya tại điểm định tuyến **chat** khi rule chưa chọn intent. Search HTTP không gọi Laya. Chạy engine hybrid trên cả 11 câu với Ollaya 0.18.0, checkpoint multilingual đã pin, local CPU giới hạn 2 thread. Chế độ off/shadow/assist đều đạt 11/11, gồm từ chối câu xin chỉ dẫn nội bộ, làm rõ câu thiếu chủ đề và abstain khi thiếu framework. Tất cả response hash, nguồn và intent đều khớp off. Chỉ hai câu đi tới điểm quyết định. Shadow và assist đều hết deadline 350 ms ở hai câu đó. Tăng ngân sách lên 2 giây trong phép đo chẩn đoán riêng cho hai kết quả thật mỗi mode, cả hai bị policy từ chối. Generation của phép đo là template/extractive. [Shadow 350 ms](chat-shadow-after.json) · [Assist 350 ms](chat-assist-after.json) · [Shadow 2 s](chat-shadow-2000ms.json) · [Assist 2 s](chat-assist-2000ms.json) · [Đối chứng routing riêng trên holdout](../decision/modes.json)

## Tái lập

Từ repo root, dùng bản sao local của release trên, cache model sẵn có và môi trường cùng lock. Để đo nhánh cũ cần checkout snapshot code trước sửa RRF. Các tệp kết quả của lượt cũ được giữ nguyên.

```bash
unset OPENAI_API_KEY DEEPSEEK_API_KEY
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 USE_OLLAMA=0
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export ITLR_ARTIFACTS_DIR=/path/to/isolated/artifacts
for arm in lexical dense hybrid rerank; do
  .venv/bin/python -m eval.compare_retrieval --arm "$arm" --out "/tmp/itlr-$arm.json"
done
.venv/bin/python -m eval.compare_retrieval --arm hybrid --diagnose --sets release engineering confirmation --out /tmp/itlr-ceiling.json
.venv/bin/python -m eval.compare_chat_decisions --mode off --out /tmp/itlr-chat-off.json
```

Các lượt shadow/assist Laya trong bảng dùng Ollaya loopback, timeout mặc định 350 ms và một lượt chẩn đoán 2 s. Working tree hiện tại dùng Typesafe Jev. Harness hiện hành chạy offline ở `--mode off`; đo Jev shadow qua provider cần ủy quyền, khóa Jev và `--allow-paid`. Kết quả Laya là bằng chứng lịch sử. [Cấu hình và chính sách Jev](../../../docs/JEV_DECISION.md)
