"""Regression: TF-IDF must never be fitted on the held-out test split."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "DataLake" / "etl_pipeline" / "etl_pipeline" / "utils"))

from ml_text import fit_text_vectorizer  # noqa: E402


def test_vectorizer_does_not_learn_test_vocabulary():
    vectorizer, x_train, x_test = fit_text_vectorizer(
        ["docker container tutorial", "python function tutorial"],
        ["kubernetes secret token"],
    )
    assert "docker" in vectorizer.vocabulary_
    assert "kubernetes" not in vectorizer.vocabulary_
    assert x_test.nnz == 0
    assert x_train.shape[0] == 2


def test_grid_search_fits_vocabulary_inside_each_cv_fold():
    from ml_text import make_text_search
    from sklearn.model_selection import cross_validate, StratifiedKFold
    from sklearn.pipeline import Pipeline

    search = make_text_search({"C": [1.0], "solver": ["liblinear"]}, cv=2)
    assert isinstance(search.estimator, Pipeline)
    texts = ["common uniquezero", "common uniqueone", "common uniquetwo", "common uniquethree"]
    labels = [0, 1, 0, 1]
    folds = list(StratifiedKFold(2).split(texts, labels))
    results = cross_validate(search.estimator, texts, labels, cv=folds, return_estimator=True)
    for estimator, (_, validation) in zip(results["estimator"], folds):
        vocabulary = estimator.named_steps["tfidf"].vocabulary_
        assert all(texts[i].split()[1] not in vocabulary for i in validation)
    search.fit(texts, labels)
    assert len(search.best_estimator_.predict(["common uniquezero"])) == 1
