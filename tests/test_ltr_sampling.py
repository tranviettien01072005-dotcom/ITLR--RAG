"""Regression: LTR hard negatives must exclude every relevant item, including positives
beyond pos_cap; otherwise the model is trained with positive labels as negatives."""

import numpy as np
import pytest

from eval.build_ltr import sample_negatives


def test_uncapped_positive_is_never_a_hard_negative():
    rng = np.random.default_rng(1)
    candidates = [1, 2, 3, 4, 5]  # 4 is relevant but beyond the selected pos_cap
    selected = {1}
    negs = sample_negatives(candidates, relevant={1, 4}, selected=selected,
                            neg_per_query=8, n_items=20, rng=rng)
    assert 4 not in negs
    assert 1 not in negs
    assert len(negs) == 8


def test_insufficient_negative_pool_is_rejected_before_sampling():
    class NoDraw:
        def integers(self, *_args, **_kwargs):
            pytest.fail("Impossible sampling must fail before drawing")

    with pytest.raises(ValueError, match="negative"):
        sample_negatives([0], relevant={0}, selected={0}, neg_per_query=1,
                         n_items=1, rng=NoDraw())


def test_negative_sampling_is_unique_and_bounded_at_capacity():
    result = sample_negatives([1, 1, 2, 3], relevant={0}, selected={0},
                              neg_per_query=3, n_items=4, rng=np.random.default_rng(1))
    assert sorted(result) == [1, 2, 3]
