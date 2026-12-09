import numpy as np
from src.rigour import make_time_blocks, block_metrics, retrain_decision


def test_make_time_blocks_equal_width():
    t = np.arange(0, 1000)
    b = make_time_blocks(t, n_blocks=4)
    assert set(np.unique(b)) == {0, 1, 2, 3}
    assert b[0] == 0 and b[-1] == 3


def _toy(n=4000, frauds=120, seed=1):
    rng = np.random.default_rng(seed)
    y = np.zeros(n, dtype=int)
    y[:frauds] = 1
    rng.shuffle(y)
    scores = np.where(y == 1, rng.uniform(0.6, 1.0, n), rng.uniform(0.0, 0.7, n))
    block = np.repeat([0, 1], n // 2)
    return scores, y, block


def test_block_metrics_shape_and_interval():
    s, y, b = _toy()
    res = block_metrics(s, y, b, n_boot=100)
    assert set(res) == {0, 1}
    for m in res.values():
        assert set(m) == {"rows", "frauds", "pr_auc", "pr_lo", "pr_hi", "roc_auc"}
        assert m["pr_lo"] <= m["pr_auc"] <= m["pr_hi"] + 1e-9
    assert sum(m["frauds"] for m in res.values()) == y.sum()


def test_block_metrics_same_seed_same_answer():
    s, y, b = _toy()
    assert block_metrics(s, y, b, n_boot=50) == block_metrics(s, y, b, n_boot=50)


def test_block_without_frauds_gives_nan_not_crash():
    s, y, b = _toy()
    y[b == 1] = 0
    res = block_metrics(s, y, b, n_boot=20)
    assert np.isnan(res[1]["pr_auc"])


def test_retrain_never_fires_on_backtest():
    fire, flags = retrain_decision([0.977, 0.861, 0.927, 0.860], [111, 105, 120, 110])
    assert not fire and flags == ["ok"] * 4


def test_retrain_fires_after_two_weak_in_a_row():
    fire, flags = retrain_decision([0.9, 0.78, 0.75], [150, 150, 150])
    assert fire and flags == ["ok", "weak", "weak"]


def test_retrain_one_weak_then_ok_does_not_fire():
    fire, _ = retrain_decision([0.78, 0.9, 0.78], [150, 150, 150])
    assert not fire


def test_retrain_skips_windows_with_too_few_frauds():
    fire, flags = retrain_decision([0.5, 0.5], [30, 40])
    assert not fire and flags == ["skip", "skip"]