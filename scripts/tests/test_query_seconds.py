"""sweep.query_seconds' end-to-end term with K queries per build (the K sweep)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pytest import approx  # noqa: E402

from sweep import FN_OVERHEAD, query_seconds  # noqa: E402

REC = {"build_s": 1.0, "count_s": 0.5, "interval_s": 2.0}


def test_k_scales_the_queries_of_each_sample():
    # describe 2.0 + 0.3, warm-up max(1, 1 + 4 x 0.5), samples max(1.2, 10 x 3.0), overhead
    assert query_seconds(REC, "end-to-end", n=10, k=4) == approx(2.0 + 0.3 + 3.0 + 30.0 + FN_OVERHEAD)


def test_k_defaults_to_one_query():
    assert query_seconds(REC, "end-to-end", n=10) == approx(2.0 + 0.3 + 1.5 + 15.0 + FN_OVERHEAD)
