"""Build item embeddings + calibration cho ô TÌM KIẾM ngữ nghĩa.

Chạy SAU build_model.py (cần artifacts/item_list.pkl để căn đúng thứ tự với app).
Ghi ra:
  - artifacts/embeddings.pkl     : vector embedding của từng item (float32, n x 384)
  - artifacts/search_meta.pkl    : {model_name, lo, hi} để app mã hóa truy vấn + calibrate

    python build_embeddings.py

Lưu ý: chạy bằng CÙNG Python dùng để chạy app (python hệ thống) để thống nhất môi trường.
"""

import os
import pickle

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from sklearn.feature_extraction.text import TfidfVectorizer

from itlr import config
from itlr.core.embeddings import encode_passages, load_release_model, meta_from_preset, pin_encoder, resolve_preset
from itlr.core.recommender import strip_accents

ARTIFACTS = str(config.ARTIFACTS_DIR)


def write_char_index(items, out_dir):
    """Char n-gram TF-IDF (bỏ dấu) trên title+topics+category — chịu lỗi chính tả/thiếu dấu."""
    searchable = [
        strip_accents(f"{r['title']} {r['topics']} {r['category']}")
        for _, r in items.iterrows()
    ]
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=1)
    matrix = vec.fit_transform(searchable)
    with open(os.path.join(out_dir, "char_vectorizer.pkl"), "wb") as f:
        pickle.dump(vec, f)
    with open(os.path.join(out_dir, "char_matrix.pkl"), "wb") as f:
        pickle.dump(matrix, f)
    return matrix.shape


def build_char_index(items):
    shape = write_char_index(items, ARTIFACTS)
    print(f"Đã lưu char_vectorizer.pkl + char_matrix.pkl {shape}")


def build_text(row):
    """Câu tự nhiên để encode. Lowercase để embedding bất biến với HOA/thường
    (khớp với việc lowercase truy vấn trong search_by_embedding)."""
    return (
        f"{str(row['title']).strip()}. "
        f"Thể loại: {str(row['category']).strip()}. "
        f"Chủ đề: {str(row['topics']).strip()}. "
        f"{str(row['description']).strip()}"
    ).lower()


def main():
    with open(os.path.join(ARTIFACTS, "item_list.pkl"), "rb") as f:
        items = pickle.load(f).reset_index(drop=True)
    n = len(items)
    print(f"Items: {n}")

    preset = pin_encoder(resolve_preset())
    print(f"Embedding model: {preset['model_name']}")
    model = load_release_model(preset)
    texts = [build_text(row) for _, row in items.iterrows()]
    embeddings = encode_passages(model, texts, preset, batch_size=64, show_progress_bar=True)

    with open(os.path.join(ARTIFACTS, "embeddings.pkl"), "wb") as f:
        pickle.dump(embeddings, f)
    with open(os.path.join(ARTIFACTS, "search_meta.pkl"), "wb") as f:
        pickle.dump(meta_from_preset(preset), f)
    print(f"Đã lưu embeddings.pkl {embeddings.shape} + search_meta.pkl")

    build_char_index(items)


if __name__ == "__main__":
    main()
