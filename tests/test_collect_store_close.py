"""Close must release SQLite even when final commit fails, without hiding data loss."""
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
