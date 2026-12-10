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


def test_a_materialize_the_probes_limit_skipped_is_estimated_at_twice_the_count():
    """A probe at kermit's default limit (4 GiB) skipped `materialize` and recorded no M, but
    the sweep's limit (sweep.MATERIALIZE_MAX_BYTES, 64 GiB) runs it: such a query is estimated
    at M = 2t (the pilot: materialize 1.1-1.3x count, about 2x on H2O and Oxford)."""
    from sweep import MATERIALIZE_MAX_BYTES, skipped_materialize_bytes
    skipped = {**REC, "count_s": 10.0, "materialize_s": None,
               "materialize_note": "skipped: 8000000000 bytes over 4294967296"}
    assert skipped_materialize_bytes(skipped) == 8_000_000_000 <= MATERIALIZE_MAX_BYTES
    m = 20.0
    assert query_seconds(skipped, "materialize", n=10) == approx(
        2.0 + 0.3 + max(1, m) + max(1.2, 10 * m) + FN_OVERHEAD)


def test_a_materialize_the_sweeps_limit_still_skips_adds_nothing():
    over = {**REC, "count_s": 10.0, "materialize_s": None,
            "materialize_note": "skipped: 100000000000 bytes over 68719476736"}
    assert query_seconds(over, "materialize", n=10) == approx(2.0 + 0.3)
    no_note = {**REC, "count_s": 10.0, "materialize_s": None}
    assert query_seconds(no_note, "materialize", n=10) == approx(2.0 + 0.3)
    from sweep import skipped_materialize_bytes
    assert skipped_materialize_bytes(no_note) is None
    assert skipped_materialize_bytes({**no_note, "materialize_note": "something else"}) is None
