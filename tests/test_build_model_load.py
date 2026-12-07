"""Hồi quy bug V2: build_model từng nổ cả hàng có ô rỗng âm thầm (35/5060 items).

Sàn "no silent fallback": ô rỗng TÙY CHỌN (topics/…) không được giết cả item;
chỉ item thiếu dữ liệu CỐT LÕI mới bị loại, và phải log đếm.
"""

import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest

pd = pytest.importorskip("pandas")

from itlr.pipelines.build_model import load_catalog_items  # noqa: E402
from itlr.pipelines import build_model  # noqa: E402


def _write_catalog(tmp_path: Path) -> Path:
    p = tmp_path / "catalog.csv"
    pd.DataFrame([
        # row đầy đủ (legacy-style)
        {"item_id": 1, "title": "Học SSH", "type": "Tài liệu", "level": "Cơ bản",
         "description": "SSH cơ bản", "category": "Quản trị hệ thống & Linux",
         "topics": "ssh,linux", "instructor": "AI", "platform": "In-house",
         "link": "https://x/1"},
        # row crawl-style: topics/instructor RỖNG — phải SỐNG SÓT (bug cũ nổ cả hàng)
        {"item_id": 5001, "title": "MDN Blog Post", "type": "Tài liệu", "level": "Trung cấp",
         "description": "Post nội dung thật", "category": "Lập trình Web",
         "topics": "", "instructor": "", "platform": "MDN", "link": "https://a/b"},
        # row thiếu MÔ TẢ — cốt lõi → bị loại (dự kiến, có log)
        {"item_id": 5002, "title": "No description", "type": "Tài liệu", "level": "",
         "description": "", "category": "Lập trình", "topics": "x",
         "instructor": "y", "platform": "z", "link": "https://a/c"},
    ]).to_csv(p, index=False)
    return p


def test_empty_optional_cells_survive(tmp_path):
    df = load_catalog_items(_write_catalog(tmp_path))
    # 2 of 3: ô tùy chọn rỗng giữ hàng; item thiếu description (cốt lõi) bị loại
    assert len(df) == 2
    mdn = df[df["item_id"] == 5001]
    assert len(mdn) == 1
    row = mdn.iloc[0]
    assert row["topics"] == ""
    assert row["instructor"] == ""


def test_missing_core_cell_dropped(tmp_path):
    df = load_catalog_items(_write_catalog(tmp_path))
    assert 5002 not in df["item_id"].tolist()


def test_no_nan_values_after_load(tmp_path):
    df = load_catalog_items(_write_catalog(tmp_path))
    fillable = ["topics", "instructor", "platform", "link", "level", "type"]
    cols = [c for c in fillable if c in df.columns]
    assert not df[cols].isna().any().any(), "cột tùy chọn không được để NaN sau load"


@pytest.mark.parametrize("topics", ["kubernetes,cloud", ""])
def test_build_without_indexable_topic_terms(tmp_path, monkeypatch, caplog, topics):
    catalog = _write_catalog(tmp_path)
    items = load_catalog_items(catalog)
    items["topics"] = topics
    items.to_csv(catalog, index=False)
    monkeypatch.setattr(build_model.config, "ITEMS_CSV", catalog)
    monkeypatch.setattr(build_model.config, "ARTIFACTS_DIR", tmp_path)
    monkeypatch.setenv("ITLR_ARTIFACTS_DIR", str(tmp_path))

    build_model.main()

    with (tmp_path / "retrieval_model.pkl").open("rb") as f:
        model = pickle.load(f)
    assert set(model["vectorizers"]) == set(model["matrices"]) == {"full", "title"}
    assert model["matrices"]["full"].shape[0] == len(items)
    result = build_model.search_by_query(items, model, "SSH", top_n=1)
    assert result[0]["item_id"] == 1
    assert "topics" in caplog.text


def test_build_requires_indexable_full_text(tmp_path, monkeypatch):
    catalog = _write_catalog(tmp_path)
    items = load_catalog_items(catalog)
    for column in items.columns.difference(["item_id", "link"]):
        items[column] = items[column].iloc[0]
    items.to_csv(catalog, index=False)
    monkeypatch.setattr(build_model.config, "ITEMS_CSV", catalog)
    monkeypatch.setattr(build_model.config, "ARTIFACTS_DIR", tmp_path)
    monkeypatch.setenv("ITLR_ARTIFACTS_DIR", str(tmp_path))

    with pytest.raises(ValueError, match="After pruning, no terms remain"):
        build_model.main()
    assert not (tmp_path / "retrieval_model.pkl").exists()
