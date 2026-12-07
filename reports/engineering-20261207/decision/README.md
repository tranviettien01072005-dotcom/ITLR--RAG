# Decision, Agent và generation trên CPU, 2026-12-07

## Phạm vi và cách đọc kết quả

FastAPI xử lý inference, Express và PostgreSQL nắm trạng thái học tập. `plan`, `evaluate` và `coach` dùng tool cố định. Hai binary cục bộ được chạy tuần tự cho các phép đo độc lập. Ollaya decision và Ollama generation đều gắn loopback, cloud key được unset. Máy i7-8650U có 4 core vật lý, 8 CPU logic và 15.221 MiB RAM. Các tác vụ khác trên máy có thể ảnh hưởng latency.

- [Holdout 350 ms](holdout-350.json) và [3000 ms](holdout-3000.json) dùng cùng checkpoint, câu hỏi, ngưỡng, SHA-256 dataset và split H. Trong 53 case, 49 có nhãn intent và 4 thuộc safety. Triển khai benchmark so sánh các arm trên cùng dự đoán đã đo. Trên cả 49 case routable, 350 ms cho 0 phản hồi có nhãn và 3000 ms cho 49 phản hồi. Khi backend không trả label, benchmark tính một lần dự đoán thiếu. [Tài liệu và ngưỡng nghiệm thu](../../../docs/DECISION_POC.md)
- [Phép chạy các mode](modes.json) dùng client thật trên từng lượt độc lập với cache tắt. Off, shadow và assist dùng cùng 49 case. `off` là cấu hình phục vụ. `enforce` chưa có hợp đồng hoặc dữ liệu độc lập để cho phép triển khai. Giá trị p95 nhỏ khi circuit mở đo đường fallback.
- [Chat SSE](generation.json) dùng Qwen 2.5 3B thật, corpus 283 tài nguyên và một client. Case gửi lần lượt là “How do Dockerfile parser directives work?”, “How are promises chained in JavaScript?” và lặp câu đầu. 3/3 trả `llm_extractive`, citation hợp lệ và hoàn thành stream. Hai prompt mới mất 63,071 s và 82,562 s. Riêng Ollama đánh giá prompt trong 50,131 s và 75,410 s. Lượt lặp dùng lại 1.007 token đầu trong KV cache, mất 5,006 s. SLO 45 s cho hai câu mới **FAIL**. Các số này đo qua FastAPI HTTP và SSE, human faithfulness chưa đo.
- Các test decision/agent trên working tree đạt 125/125 trong 6,39 s. Ruff và compileall đã chạy cho code Python liên quan. Các phép kiểm bao gồm định danh câu hỏi/model đã calibration, phản hồi sai contract, admission deadline, late worker exception, checksum benchmark và phân biệt latency của phản hồi hợp lệ với fallback. Phép kiểm prompt injection dùng guard regression có sẵn của dự án. Đánh giá khả năng dạy học và chất lượng quyết định về evidence vẫn cần nhãn độc lập.

## Tái lập

Dùng môi trường CPU, giữ nguyên calibration đã pin, khởi động Ollaya sidecar như hướng dẫn triển khai. Chạy hai deadline từ cùng thư mục checkout với `--out` trỏ tới file mới. Chạy tests với cloud key đã unset. [Runbook sidecar](../../../deploy/laya-poc/README.md)

```bash
env -u OPENAI_API_KEY -u DEEPSEEK_API_KEY .venv/bin/python -m eval.eval_decision_routing --split holdout --cache off --timeout-ms 350
env -u OPENAI_API_KEY -u DEEPSEEK_API_KEY .venv/bin/python -m eval.eval_decision_routing --split holdout --cache off --timeout-ms 3000
env -u OPENAI_API_KEY -u DEEPSEEK_API_KEY USE_OLLAMA=0 DISABLE_RERANKER=1 ITLR_LLM_LOCAL_ONLY=0 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest -q -o addopts='' tests/test_agent.py tests/test_decision_client_faults.py tests/test_decision_contracts_policy.py tests/test_decision_chatbot_integration.py
```
