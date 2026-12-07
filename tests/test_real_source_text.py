import pandas as pd
from itlr.pipelines.build_embeddings_v2 import build_text


def test_embedding_builders_preserve_metadata_fallback_and_verbatim_source():
    from itlr.pipelines import build_embeddings as legacy

    row = dict(title=' Đồ Thị ', category='Thuật Toán ', topics='', description=' DuYỆT ')
    expected = 'đồ thị. thể loại: thuật toán. chủ đề: . duyệt'
    assert legacy.build_text({**row, 'full_text': ' Exact Source '}) == expected
    for full_text in (None, '', ' \t'):
        assert build_text({**row, 'full_text': full_text}) == expected
    assert build_text({**row, 'full_text': ' Exact Source '}) == 'Exact Source'


def test_char_indexes_match_queries_in_catalog_row_order(tmp_path, monkeypatch):
    import pickle

    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer

    from itlr.pipelines import build_embeddings as legacy
    from itlr.pipelines import build_embeddings_v2 as v2

    items = pd.DataFrame([
        dict(title='Đồ Thị', topics='BFS', category=''),
        dict(title='Mạng', topics='', category='Máy tính'),
    ], index=[9, 2])
    staging = tmp_path / 'candidate'
    staging.mkdir()
    monkeypatch.setattr(legacy, 'ARTIFACTS', str(tmp_path))
    legacy.build_char_index(items)
    v2.build_char_index(items, str(staging))

    reference = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 4), min_df=1)
    expected = reference.fit_transform(['do thi bfs', 'mang may tinh'])
    for directory in (tmp_path, staging):
        with (directory / 'char_vectorizer.pkl').open('rb') as stream:
            vectorizer = pickle.load(stream)
        with (directory / 'char_matrix.pkl').open('rb') as stream:
            matrix = pickle.load(stream)
        assert vectorizer.vocabulary_ == reference.vocabulary_
        np.testing.assert_array_equal(vectorizer.idf_, reference.idf_)
        assert (matrix != expected).nnz == 0

def test_real_fulltext_preserves_exact_source_case():
    row = pd.Series(dict(title='Python', category='Programming', topics='python', description='short', full_text='Exact Source Text: Lists preserve order.'))
    assert build_text(row) == row['full_text']

def test_lexical_index_includes_source_body_beyond_description():
    from itlr.core.recommender import build_field_corpus
    rows=pd.DataFrame([dict(title='Guide',category='Web',topics='web',type='Tài liệu',instructor='Docs',platform='Official',description='Intro',full_text='UniqueParserEvidence')])
    assert 'uniqueparserevidence' in build_field_corpus(rows,'full')[0]

def test_index_catalog_keeps_evidence_provenance():
    from itlr.pipelines.build_model import index_catalog
    rows=pd.DataFrame([dict(item_id=1,title='Docs',type='Tài liệu',description='source',category='Web',topics='web',instructor='Docs',platform='Official',link='https://example.org',origin='crawl:official',full_text='Exact evidence',crawl_license='MIT')])
    result=index_catalog(rows)
    assert result.iloc[0]['full_text']=='Exact evidence'
    assert result.iloc[0]['origin']=='crawl:official'


def test_crawled_sections_and_code_keep_their_source_text():
    from itlr.collect.extract import extract_page_text, strip_boilerplate
    from itlr.pipelines.build_embeddings_v2 import document_chunks

    html = '<main><h2>Retry</h2><p>Use backoff.</p><pre>if retry:\n    wait()\n\n    run()</pre><h2>Timeout</h2><p>Set a deadline.</p></main>'
    raw = strip_boilerplate(extract_page_text(html))
    chunks = list(document_chunks(dict(item_id=1, title='Requests', link='https://example.org/docs', full_text=raw)))
    assert [row['section'] for row in chunks] == ['Retry', 'Timeout']
    assert 'if retry:\n    wait()\n\n    run()' in chunks[0]['chunk_text']
    assert all(row['chunk_text'] in raw and row['document_title'] == 'Requests' for row in chunks)
    assert chunks[0]['source_url'] == 'https://example.org/docs'


def test_metadata_only_chunks_cannot_be_cited(chunk_index):
    from itlr.pipelines.build_embeddings_v2 import document_chunks

    row = dict(item_id=9, title='Docker', category='DevOps', topics='containers',
               description='A course', link='https://example.org')
    chunks = list(document_chunks(row))
    index = chunk_index(chunks, [[1., 0.]])
    hit = index.search('Docker', [1., 0.])[0]
    assert hit['evidence_kind'] == 'catalog_metadata'
    assert hit['chunk_id'] is None
