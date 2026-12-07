"""Build embeddings V2 — có CHUNKING cho tài liệu dài (khác build_embeddings legacy).

Khác biệt so với bản legacy:
- Text mỗi item được CHIA ĐOẠN (itlr.collect.chunk.chunk_text) rồi encode TỪNG đoạn;
  vector item = mean các vector đoạn → chuẩn hóa L2 (giữ 1:1 hàng ↔ item — hợp đồng
  search hiện có không đổi), tài liệu dài không mất đuôi.
- Ghi thêm `chunk_meta.pkl`: (item_id, chunk_idx, chunk_text) phục vụ trích dẫn chi tiết.
- Ghi MANIFEST đầu-level cho quy trình theo phiên bản: n_items, n_chunks, dim,
  model, hash nguồn, thời gian.

Chạy: ITLR_ARTIFACTS_DIR=<staging> ITLR_ITEMS_CSV=<catalog.csv> \
      python -m itlr.pipelines.build_embeddings_v2
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import numpy as np  # noqa: E402

from itlr import config  # noqa: E402
from itlr.collect.chunk import section_chunks  # noqa: E402
from itlr.core.chunks import ranking_text  # noqa: E402
from itlr.core.embeddings import encode_passages, load_release_model, meta_from_preset, pin_encoder, resolve_preset  # noqa: E402
from itlr.pipelines.build_embeddings import build_text as metadata_text, write_char_index  # noqa: E402


def build_text(row) -> str:
    """Giữ nguyên hoa/thường của nguồn; dùng metadata như bản legacy nếu thiếu nội dung."""
    full_text = row.get("full_text", "")
    if isinstance(full_text, str) and full_text.strip():
        return full_text.strip()
    return metadata_text(row)


def document_chunks(row):
    full_text = row.get("full_text", "")
    has_source = isinstance(full_text, str) and bool(full_text.strip())
    text = build_text(row)
    passages = dict.fromkeys(section_chunks(text)) or {("", text): None}
    for index, (section, text) in enumerate(passages):
        yield {
            "item_id": int(row["item_id"]), "chunk_idx": index, "chunk_text": text,
            "document_title": str(row.get("title") or ""), "section": section,
            "source_url": str(row.get("link") or ""),
            "evidence_kind": "source_text" if has_source else "catalog_metadata",
        }


def build_char_index(items, out_dir: str):
    """Char n-gram TF-IDF (bỏ dấu) trên title+topics+category — như bản legacy."""
    shape = write_char_index(items, out_dir)
    print(f"[OK] char_vectorizer.pkl + char_matrix.pkl {shape}")


def catalog_embedding_text(row):
    from itlr.retrieval.service import catalog_heading

    heading = catalog_heading(row)
    description = row.get("description")
    if isinstance(description, str) and description.strip():
        return heading + "\n" + description.strip()[:320]
    return heading


def main() -> int:
    out_dir = str(config.current_dir())
    with open(os.path.join(out_dir, "item_list.pkl"), "rb") as f:
        items = pickle.load(f).reset_index(drop=True)
    n = len(items)
    preset = pin_encoder(resolve_preset())
    print(f"[i] Items: {n} — model: {preset['model_name']} — dir: {out_dir}")

    model = load_release_model(preset)

    t0 = time.time()
    # ---- chunking + encode từng đoạn (tài liệu dài không bị cắt đuôi) ----
    all_passages: list[str] = []
    owner: list[int] = []          # index item mà đoạn thuộc về
    chunk_meta_rows: list[dict] = []
    for i, (_, row) in enumerate(items.iterrows()):
        for chunk in document_chunks(row):
            all_passages.append(ranking_text(chunk))
            owner.append(i)
            chunk_meta_rows.append(chunk)
    print(f"[i] Đoạn (chunks): {len(all_passages)} từ {n} items "
          f"(trung bình {len(all_passages)/max(1, n):.2f}/item)")

    chunk_embs = encode_passages(model, all_passages, preset,
                                 batch_size=32, show_progress_bar=True)
    with open(os.path.join(out_dir, "chunk_embeddings.pkl"), "wb") as f:
        pickle.dump(np.asarray(chunk_embs, dtype=np.float32), f)
    # ---- gộp mean + chuẩn hóa L2 về đúng n hàng ----
    emb = np.zeros((n, chunk_embs.shape[1]), dtype=np.float32)
    counts = np.zeros(n, dtype=np.int64)
    for pos, o in enumerate(owner):
        emb[o] += chunk_embs[pos]
        counts[o] += 1
    counts[counts == 0] = 1
    emb /= counts.reshape(-1, 1).astype(np.float32)
    norms = np.linalg.norm(emb, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    emb = (emb / norms).astype(np.float32)
    print(f"[OK] Encode xong {time.time()-t0:.1f}s — dim {emb.shape[1]}")

    with open(os.path.join(out_dir, "embeddings.pkl"), "wb") as f:
        pickle.dump(emb, f)
    meta = meta_from_preset(preset)
    meta["catalog_vectors"] = encode_passages(model, [catalog_embedding_text(r) for r in items.to_dict("records")], preset)
    with open(os.path.join(out_dir, "search_meta.pkl"), "wb") as f:
        pickle.dump(meta, f)
    with open(os.path.join(out_dir, "chunk_meta.pkl"), "wb") as f:
        pickle.dump({"rows": chunk_meta_rows, "n_items": n, "dim": int(emb.shape[1])}, f)

    build_char_index(items, out_dir)

    catalog_hash = ""
    cat_path = str(config.ITEMS_CSV)
    if os.path.isfile(cat_path):
        with open(cat_path, "rb") as f:
            catalog_hash = hashlib.file_digest(f, "sha256").hexdigest()[:16]
    manifest = {
        "step": "embeddings_v2",
        **meta_from_preset(preset),
        "n_items": n,
        "n_chunks": len(all_passages),
        "dim": int(emb.shape[1]),
        "items_csv": cat_path,
        "catalog_sha256_16": catalog_hash,
        "ok": True,
    }
    with open(os.path.join(out_dir, "EMBEDDINGS_MANIFEST.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("[OK] Hoàn tất build_embeddings_v2:\n" + json.dumps(
        manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
