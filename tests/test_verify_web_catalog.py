"""Catalog-vs-artifact verification tests (synthetic fixtures)."""

from scripts import verify_web_catalog
import pytest


def _row(item_id, origin='crawl:fixture', link='https://example.test/x'):
    return {'item_id': str(item_id), 'title': f'item {item_id}', 'origin': origin, 'link': link}


def test_candidate_with_synthetic_rows_is_rejected():
    row = {**_row(1, origin='legacy:synthetic'), 'full_text': 'body'}
    with pytest.raises(ValueError, match='only real crawl'):
        verify_web_catalog._check_index_rows([row], [dict(row)])


def test_reports_missing_ids_and_broken_links(tmp_path):
    source = tmp_path / 'source.csv'
    source.write_text('item_id\n5001\n5002\n')
    report = verify_web_catalog.compare([_row(5001), _row(5002)],
                                        [_row(5001, link='javascript:alert(1)')])
    assert report['missing'] == ['5002']
    assert report['invalid_links'] == ['5001']
    assert report['ok'] is False


def test_duplicate_ids_and_stale_crawl_rows(tmp_path):
    report = verify_web_catalog.compare(
        [_row(5001)],
        [_row(5001), _row(5001), _row(5000)],
    )
    assert report['duplicate_ids'] == ['5001']
    assert report['stale_crawl'] == ['5000']
    assert report['ok'] is False


def test_community_rows_are_not_treated_as_missing(tmp_path):
    report = verify_web_catalog.compare(
        [_row(5001)],
        [_row(5001), _row(9000, origin='', link='')],
    )
    assert report['missing'] == []
    assert report['invalid_links'] == []
    assert report['ok'] is True


def test_release_requires_nonempty_canonical_unique_ids_and_matching_identity():
    assert not verify_web_catalog.compare([], [])['ok']
    assert not verify_web_catalog.compare([_row(1)], [_row(1), _row('01')])['ok']
    assert not verify_web_catalog.compare([_row(1)], [_row(1, link='https://example.test/y')])['ok']


def test_stale_crawl_or_mismatched_payload_fails_release():
    row = _row(1)
    assert not verify_web_catalog.compare([row], [row, _row(2)])['ok']
    assert not verify_web_catalog.compare([row], [{**row, 'title': 'Different'}])['ok']


def test_default_verifier_fails_when_indexed_item_payload_differs(tmp_path, monkeypatch):
    import pandas as pd
    from itlr import config, versioning
    monkeypatch.setattr(config, 'ARTIFACTS_DIR', tmp_path / 'artifacts')
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    candidate = versioning.create_version_dir()
    frame = pd.DataFrame([_row(1)])
    frame.to_csv(candidate / 'catalog.csv', index=False)
    frame.to_csv(tmp_path / 'itlr_v2_items.csv', index=False)
    frame.to_csv(tmp_path / 'web.csv', index=False)
    frame['link'] = 'https://example.test/different'
    frame.to_pickle(candidate / 'item_list.pkl')
    versioning.write_manifest(candidate, {'probe': 'ok'})
    versioning.activate(version=candidate.name)
    assert verify_web_catalog.main(['--web', str(tmp_path / 'web.csv')]) == 1


@pytest.mark.parametrize('indexed_text', ['body\nchanged', 'body\r\n', ''])
def test_candidate_checks_actual_full_text_even_with_matching_crawl_hash(tmp_path, indexed_text):
    import pandas as pd
    from itlr import versioning
    frame = pd.DataFrame([{**_row(1), 'full_text': 'body\n', 'crawl_hash': 'same'}])
    frame.to_csv(tmp_path / 'catalog.csv', index=False)
    frame['full_text'] = indexed_text
    frame.to_pickle(tmp_path / 'item_list.pkl')
    versioning.write_manifest(tmp_path, {'probe': 'ok'})

    with pytest.raises(ValueError, match='full_text'):
        verify_web_catalog.verify_candidate(tmp_path)


def test_rejects_one_crawl_identity_assigned_two_ids_in_both_catalogs():
    rows = [_row(1), _row(2)]
    report = verify_web_catalog.compare(rows, rows)
    assert not report['ok']
    assert report['aliased_ids'] == ['1', '2']


def test_report_preserves_numeric_order_and_checks_each_duplicate_source_row():
    original = _row('002', link='https://example.test/two')
    current = {**original, 'item_id': '+2', 'title': 'new title'}
    stale = _row(11, link='bad')
    report = verify_web_catalog.compare(
        [original, current, _row(10), _row(3)],
        [current, stale, _row(4, origin='community', link='bad')],
    )
    assert report == {
        'source_count': 3, 'web_count': 3, 'missing': ['3', '10'],
        'aliased_ids': ['3', '4', '10', '11'], 'duplicate_ids': ['2'], 'stale_crawl': ['11'],
        'identity_mismatches': [], 'metadata_mismatches': ['2'], 'invalid_links': ['11'],
        'ok': False,
    }


def test_explicit_missing_source_and_web_have_different_exit_codes(tmp_path):
    source, web = tmp_path / 'input.csv', tmp_path / 'missing.csv'
    args = ['--source', str(source), '--web', str(web)]
    assert verify_web_catalog.main(args) == 2
    source.write_text('item_id,origin,link\n1,crawl:fixture,https://example.test/x\n')
    assert verify_web_catalog.main(args) == 1
