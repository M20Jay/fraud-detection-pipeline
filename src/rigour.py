"""Evaluation-rigour helpers: time blocks, per-block metrics with bootstrap
intervals, and the retrain rule (Sections 10d and 10e of 03_Rigour_Pass).

Written to be reused by other projects (for example credit risk): nothing here
is specific to the fraud data.
"""
import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score


def make_time_blocks(time, n_blocks=4):
    """Cut a time column into n_blocks slices of EQUAL TIME WIDTH.

    Returns an array of block numbers 0 .. n_blocks-1, one per row.
    Row counts per block will differ, because some periods are busier.
    """
    time = np.asarray(time)
    edges = np.linspace(time.min(), time.max(), n_blocks + 1)
    return np.digitize(time, edges[1:-1])


def block_metrics(scores, labels, block_ids, n_boot=500, seed=0):
    """Per-block PR-AUC with a 95% bootstrap interval, plus ROC-AUC.

    Frauds and non-frauds are redrawn separately inside each block, so every
    redraw keeps the block's fraud count.

    Returns {block: {rows, frauds, pr_auc, pr_lo, pr_hi, roc_auc}}.
    A block with no frauds (or no non-frauds) gets NaN for the scores.
    """
    scores, labels, block_ids = map(np.asarray, (scores, labels, block_ids))
    rng = np.random.default_rng(seed)
    out = {}
    for b in np.unique(block_ids):
        s = scores[block_ids == b]
        y = labels[block_ids == b]
        pos = np.flatnonzero(y == 1)
        neg = np.flatnonzero(y == 0)
        if len(pos) == 0 or len(neg) == 0:
            out[int(b)] = dict(rows=len(y), frauds=int(y.sum()), pr_auc=np.nan,
                               pr_lo=np.nan, pr_hi=np.nan, roc_auc=np.nan)
            continue
        bs = []
        for _ in range(n_boot):
            i = np.concatenate([rng.choice(pos, len(pos)), rng.choice(neg, len(neg))])
            bs.append(average_precision_score(y[i], s[i]))
        lo, hi = np.percentile(bs, [2.5, 97.5])
        out[int(b)] = dict(rows=len(y), frauds=int(y.sum()),
                           pr_auc=average_precision_score(y, s), pr_lo=lo, pr_hi=hi,
                           roc_auc=roc_auc_score(y, s))
    return out


def retrain_decision(upper_bounds, frauds, floor=0.80, consecutive=2, min_frauds=100):
    """The 10e retrain rule.

    Go through the windows in time order. A window is:
      'skip'  if it has fewer than min_frauds frauds (too little evidence;
              it neither counts as weak nor resets the streak),
      'weak'  if its UPPER 95% bound of PR-AUC is below `floor`,
      'ok'    otherwise (a weak streak is reset).
    Retrain when `consecutive` evaluated windows in a row are weak.

    Returns (should_retrain, flags), flags being one label per window.
    """
    flags, streak, fire = [], 0, False
    for ub, n_fraud in zip(upper_bounds, frauds):
        if n_fraud < min_frauds:
            flags.append("skip")
            continue
        if ub < floor:
            flags.append("weak")
            streak += 1
            if streak >= consecutive:
                fire = True
        else:
            flags.append("ok")
            streak = 0
    return fire, flags