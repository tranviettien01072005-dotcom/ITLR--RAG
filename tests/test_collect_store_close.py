"""Close must release SQLite even when final commit fails, without hiding data loss."""
import sqlite3
from unittest.mock import Mock

import pytest

from itlr.collect.store import CollectStore


def test_close_releases_connection_and_propagates_commit_failure():
    store = CollectStore.__new__(CollectStore)
    store._conn = Mock()
    store._conn.commit.side_effect = RuntimeError('fixture commit failure')
    with pytest.raises(RuntimeError, match='fixture commit failure'):
        store.close()
    store._conn.close.assert_called_once()


def test_abort_rolls_back_item_assignment(tmp_path):
    store = CollectStore(tmp_path / "collect.sqlite")
    store.begin_assembly()
    store.assign_item_id("new-doc")
    assert store.item_id_lookup("new-doc") is not None
    store.abort()
    reopened = CollectStore(tmp_path / "collect.sqlite")
    try:
        assert reopened.item_id_lookup("new-doc") is None
    finally:
        reopened.close()


def test_legacy_id_floor_never_moves_backwards(tmp_path):
    store = CollectStore(tmp_path / "collect.db")
    try:
        store.set_item_floor(100)
        store.set_item_floor(20)
        assert store.assign_item_id("new-doc") == (101, True)
    finally:
        store.close()


def test_legacy_floor_conflict_preserves_existing_mapping(tmp_path):
    store = CollectStore(tmp_path / "collect.db")
    try:
        store.set_item_floor(10)
        assert store.assign_item_id("existing-doc") == (11, True)
        with pytest.raises(sqlite3.IntegrityError):
            store.set_item_floor(11)
        assert store.item_id_lookup("existing-doc") == 11
        assert store.item_id_lookup("legacy:floor") == 10
    finally:
        store.close()


def test_crawl_allocator_stops_at_community_namespace(tmp_path):
    store = CollectStore(tmp_path / "range.db")
    try:
        store.set_item_floor((1 << 30) - 1)
        with pytest.raises(ValueError, match="ID space"):
            store.assign_item_id("one-too-many")
        assert store.item_id_lookup("one-too-many") is None
    finally:
        store.close()
