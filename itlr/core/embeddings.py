"""Lớp trừu tượng cho embedding model — hỗ trợ model SOTA 2024 + tiền tố query/passage.

Mục tiêu: dễ dàng nâng cấp từ MiniLM (2021) lên model hiện đại (multilingual-e5,
BGE-M3) mà không phải sửa rải rác. Một số model (họ E5) BẮT BUỘC thêm tiền tố
"query: " / "passage: " mới đạt chất lượng tối đa — registry này encode đúng quy tắc đó.

Chọn model qua biến môi trường EMBEDDING_MODEL (vd: EMBEDDING_MODEL=e5-base).
App nạp tên model + tiền tố từ artifacts/search_meta.pkl nên không cần sửa code khi đổi.
"""

import hashlib
import logging
import os
from pathlib import Path
import re

import numpy as np

PRESETS = {
    "minilm": {
        "model_name": "paraphrase-multilingual-MiniLM-L12-v2",
        "query_prefix": "",
        "passage_prefix": "",
        "dim": 384,
    },
    "e5-base": {
        "model_name": "intfloat/multilingual-e5-base",
        "model_revision": "d128750597153bb5987e10b1c3493a34e5a4502a",
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
        "dim": 768,
    },
    "e5-large": {
        "model_name": "intfloat/multilingual-e5-large",
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
        "dim": 1024,
    },
    "bge-m3": {
        "model_name": "BAAI/bge-m3",
        "query_prefix": "",
        "passage_prefix": "",
        "dim": 1024,
    },
}

DEFAULT_PRESET = "e5-base"


def resolve_preset(name=None):
    """Trả về dict cấu hình preset. name có thể là khóa preset hoặc tên model HF trực tiếp."""
    name = name or os.environ.get("EMBEDDING_MODEL", DEFAULT_PRESET)
    if name in PRESETS:
        return dict(PRESETS[name])
    for preset in PRESETS.values():
        if name == preset["model_name"]:
            return dict(preset)
    return {"model_name": name, "query_prefix": "", "passage_prefix": "", "dim": None}


def _directory_digest(root):
    digest = hashlib.sha256()
    for file in sorted(root.rglob("*")):
        if file.is_file():
            digest.update(file.relative_to(root).as_posix().encode() + b"\0")
            with file.open("rb") as handle:
                digest.update(hashlib.file_digest(handle, "sha256").digest())
    return digest.hexdigest()


def pin_encoder(preset):
    """Resolve the training encoder before loading weights, including in offline mode."""
    from huggingface_hub import hf_hub_download

    name = preset["model_name"]
    path = Path(name)
    if path.is_dir():
        return {**preset, "model_name": str(path.resolve()), "model_sha256": _directory_digest(path)}
    repo = name if "/" in name else "sentence-transformers/" + name
    config = Path(hf_hub_download(repo_id=repo, filename="config.json", revision=preset.get("model_revision")))
    revision = config.parent.name
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Missing immutable encoder revision")
    return {**preset, "model_name": repo, "model_revision": revision}


def load_release_model(meta):
    from sentence_transformers import SentenceTransformer

    name = meta["model_name"]
    if "model_sha256" in meta:
        path = Path(name)
        if not path.is_dir() or _directory_digest(path) != meta["model_sha256"]:
            raise ValueError("Local encoder digest differs from release")
    elif "model_revision" in meta:
        revision = meta["model_revision"]
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision) or Path(name).is_dir():
            raise ValueError("Invalid release encoder revision or shadowed Hub model")
        return SentenceTransformer(name, revision=revision)
    else:
        logging.getLogger(__name__).warning("Legacy release has no encoder revision")
    return SentenceTransformer(name)


def load_model(model_name):
    """Compatibility entry point for callers loading an encoder by name."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


def encode_passages(model, texts, preset, batch_size=64, show_progress_bar=False):
    """Mã hóa danh sách tài liệu (thêm passage_prefix), trả về float32 đã chuẩn hóa L2."""
    prefix = preset.get("passage_prefix", "")
    prepared = [f"{prefix}{t}" for t in texts] if prefix else list(texts)
    emb = model.encode(
        prepared,
        batch_size=batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=show_progress_bar,
    )
    return emb.astype(np.float32)


def encode_query(model, query, preset):
    """Mã hóa MỘT truy vấn (thêm query_prefix), trả về vector float32 chuẩn hóa L2."""
    prefix = preset.get("query_prefix", "")
    text = f"{prefix}{query}"
    return model.encode(
        [text], normalize_embeddings=True, convert_to_numpy=True
    )[0].astype(np.float32)


def meta_from_preset(preset):
    """Thông tin lưu vào search_meta.pkl để app encode truy vấn nhất quán lúc chạy."""
    return {
        **{key: preset[key] for key in ("model_revision", "model_sha256") if key in preset},
        "model_name": preset["model_name"],
        "query_prefix": preset.get("query_prefix", ""),
        "passage_prefix": preset.get("passage_prefix", ""),
    }
