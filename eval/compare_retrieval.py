"""Compare independent retrieval arms on frozen item-level judgments, one process per arm."""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from eval.eval_lexical_real import build_model, load_items
from eval.eval_release_retrieval import metrics, peak_process_rss_mib
from itlr.catalog_identity import WEB_COLUMNS
from itlr.core.recommender import search_by_query
from itlr.retrieval.service import DEFAULT_SEARCH_MIN_PCT

SETS = (
    ('release', 'eval/release_queries.jsonl'),
    ('engineering', 'eval/engineering_queries.jsonl'),
    ('confirmation', 'eval/engineering_confirmation_queries.jsonl'),
    ('blind', 'reports/production-blockers-evidence/frozen-blind-cases.jsonl'),
    ('challenge', 'eval/discovery_challenge_queries.jsonl'),
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sequence_cases(cases, split):
    """Pair adjacent questions with disjoint judgments; preserve source order."""
    cases = [row for row in cases if row['split'] == split]
    pairs = []
    for kind, separator in (('vi', ', sau đó '), ('en', ', then '), ('negative', ', then ')):
        if kind == 'negative':
            rows = [row for row in cases if not row['judgments']]
        else:
            rows = [row for row in cases if row['kind'] == kind and len(row['judgments']) == 1]
        for left, right in zip(rows[::2], rows[1::2]):
            judgments = left['judgments'] + right['judgments']
            if len({j['item_id'] for j in judgments}) != len(judgments):
                raise ValueError('Sequential benchmark requires distinct target documents')
            pairs.append(dict(id=left['id'] + '+' + right['id'], kind=kind, split=split,
                              query=separator.join(r['query'].rstrip('?.') for r in (left, right)),
                              judgments=judgments))
    return pairs


def verify_corpus(expected, indexed):
    def projection(rows):
        projected = {int(row['item_id']): tuple(str(row.get(k) or '') for k in
                     (*WEB_COLUMNS[1:], 'full_text')) for row in rows}
        if len(projected) != len(rows):
            raise ValueError('Duplicate item IDs in comparison')
        return projected
    if projection(expected) != projection(indexed):
        raise ValueError('Indexed and benchmark source fields differ')


def eligibility(service, vector, judgments, hits, min_pct=DEFAULT_SEARCH_MIN_PCT):
    """Upper bound over the vectors actually searched, before truncation and fallback."""
    index = service.index
    directions = np.atleast_2d(vector).T
    scores = (index.vectors @ directions).max(axis=1)
    catalog = (service.catalog_vectors @ directions).max(axis=1)
    best = dict(zip(service.catalog_ids, catalog, strict=True))
    for pos, score in enumerate(scores):
        item = int(index.rows[pos]['item_id'])
        best[item] = max(float(score), best[item])
    accepted = sum(best[int(j['item_id'])] + 1e-6 >= min_pct / 100 for j in judgments)
    quotes = sum(any(int(hit['item_id']) == int(j['item_id']) and hit['evidence_kind'] == 'source_text'
                     and ' '.join(j['quote'].split()) in ' '.join(hit['excerpt'].split())
                     for hit in hits[:5]) for j in judgments)
    return {'ceiling_recall': float(accepted / len(judgments)),
            'max_cosine_by_expected_id': {str(j['item_id']): float(best[int(j['item_id'])]) for j in judgments},
            'literal_quote_recall': quotes / len(judgments)}


def summarize(rows):
    positives = [row for row in rows if row['recall'] is not None]
    negatives = [row for row in rows if row['empty_result'] is not None]
    total_ms = sum(row['wall_ms'] for row in rows)
    return {
        'queries': len(rows), 'positives': len(positives), 'negatives': len(negatives),
        **{key: float(np.mean([row[key] for row in positives])) if positives else None
           for key in ('recall', 'mrr', 'ndcg')},
        'negative_empty': (sum(row['empty_result'] for row in negatives) / len(negatives)
                           if negatives else None),
        'serial_rps': len(rows) * 1000 / total_ms,
        'wall_ms': {f'p{p}': float(np.percentile([row['wall_ms'] for row in rows], p))
                    for p in (50, 95, 99)},
        'mean_cpu_ms': float(np.mean([row['cpu_ms'] for row in rows])),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', required=True, choices=['lexical', 'dense', 'hybrid', 'rerank'])
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--min-pct', type=int, choices=range(10, 100), metavar='10–99',
                        default=DEFAULT_SEARCH_MIN_PCT, help='Evaluate a candidate discovery floor')
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--sets', nargs='+', choices=[s for s, _ in SETS],
                        default=[s for s, _ in SETS])
    selection.add_argument('--sequence-cases', choices=['dev', 'holdout'],
                           help='Compose two-step questions within one engineering split')
    parser.add_argument('--single-query', action='store_true', help='Hybrid control using only the complete query')
    parser.add_argument('--diagnose', action='store_true',
                        help='Compute cosine eligibility and literal quote coverage for hybrid')
    args = parser.parse_args()
    if args.diagnose and args.arm != 'hybrid':
        parser.error('--diagnose requires --arm hybrid')
    if args.single_query and args.arm != 'hybrid':
        parser.error('--single-query requires --arm hybrid')
    # Require cached weights and no external providers, including during import.
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', USE_OLLAMA='0')
    for key in ('OPENAI_API_KEY', 'DEEPSEEK_API_KEY'):
        os.environ.pop(key, None)
    if args.arm == 'rerank':
        os.environ['DISABLE_RERANKER'] = '0'
    else:
        os.environ['DISABLE_RERANKER'] = '1'

    corpus = ROOT / 'data/curated_resources.jsonl'
    items = load_items(corpus)
    documents = dict(zip(items.item_id, items.full_text, strict=True))
    cases = []
    hashes = {}
    for label, relative in SETS:
        if label not in (['engineering'] if args.sequence_cases else args.sets):
            continue
        path = ROOT / relative
        hashes[relative] = digest(path)
        for line in path.read_text().splitlines():
            case = json.loads(line)
            for judgment in case['judgments']:
                if judgment['quote'] not in documents[int(judgment['item_id'])]:
                    raise ValueError(f"Evidence mismatch for {case['id']}")
            cases.append({**case, 'split': case.get('split', label)})
    if args.sequence_cases:
        cases = sequence_cases(cases, args.sequence_cases)
    if len({c['id'] for c in cases}) != len(cases):
        raise ValueError('Duplicate case IDs')

    started = time.perf_counter()
    fingerprint = None
    if args.arm == 'lexical':
        lexical = build_model(items)
        def rank(query):
            return [row['item_id'] for row in search_by_query(items, lexical, query, top_n=8,
                                                              use_mmr=False)]
    else:
        from itlr.engine import load_engine
        engine = load_engine()
        fingerprint = engine.artifact_fingerprint
        verify_corpus(items.to_dict('records'), engine.items.fillna('').to_dict('records'))
        service = engine.search_index['retrieval']
        search = engine._search_one if args.single_query else engine.search
        if args.arm == 'rerank' and service.reranker is None:
            raise RuntimeError('Cross-encoder unavailable')
        def rank(query):
            if args.arm != 'dense':
                return [row['item_id'] for row in search(query, min_pct=args.min_pct)['results']]
            # Raw E5 query, exact chunk inner products, same floor as serving.
            vector = service.vector(query).reshape(1, -1)
            return [row['item_id'] for row in service.index.search(
                '', vector, unique_items=True, min_relevance=args.min_pct / 100)]

    load_s = time.perf_counter() - started
    rows = []
    for case in cases:
        start, cpu = time.perf_counter(), time.process_time()
        diagnostic = {}
        if args.diagnose and case['judgments']:
            vectors = []
            encode = service.vector
            def capture(text):
                vector = encode(text)
                vectors.append(vector.ravel())
                return vector
            with patch.object(service, 'vector', side_effect=capture) as calls:
                hits = search(case['query'], min_pct=args.min_pct)['results']
            ranked = [int(hit['item_id']) for hit in hits]
            diagnostic = eligibility(service, vectors, case['judgments'], hits, args.min_pct)
            diagnostic['query_changed'] = calls.call_args_list[0].args[0] != case['query']
            diagnostic['encoded_queries'] = len(vectors)
        else:
            ranked = [int(i) for i in rank(case['query'])]
        elapsed, cpu_ms = 1000 * (time.perf_counter() - start), 1000 * (time.process_time() - cpu)
        expected = {int(j['item_id']) for j in case['judgments']}
        rows.append(dict(id=case['id'], split=case['split'], kind=case['kind'], ranked=ranked,
                         expected=sorted(expected), wall_ms=elapsed, cpu_ms=cpu_ms,
                         **diagnostic, **metrics(ranked, expected, 5)))
    groups = defaultdict(list)
    for row in rows:
        groups[row['split']].append(row)
        groups[row['split'] + '/' + row['kind']].append(row)
    report = dict(arm=args.arm, backend='qdrant' if args.arm != 'lexical' else None,
                  min_pct=args.min_pct if args.arm != 'lexical' else None,
                  model_load_s=load_s, peak_process_rss_mib=peak_process_rss_mib(),
                  k=5, items=len(items), artifact=fingerprint, inputs_sha256=hashes,
                  corpus_sha256=digest(corpus), groups={g: summarize(v) for g, v in groups.items()},
                  rows=rows, faithfulness=None, human_citation_support=None,
                  diagnostics=args.diagnose,
                  sequence_cases=args.sequence_cases, single_query=args.single_query,
                  scope='one serial pass, engineer-authored item judgments; diagnostic timing includes extra scoring')
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    return 0 if rows and any(row["expected"] for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())
