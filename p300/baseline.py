"""Per-epoch, per-channel baseline subtraction; no temporal filtering."""
import numpy as np


def correct_baseline(data, times, window=(-0.2, 0.)):
    """Return a corrected copy and offsets for this epoch only (inclusive window)."""
    x = np.asarray(data, dtype=float)
    t = np.asarray(times, dtype=float)
    if x.ndim != 2 or t.shape != (len(x),):
        raise ValueError("Baseline wymaga macierzy próbki × kanały i odpowiadających czasów.")
    lo, hi = window
    mask = (t >= lo) & (t <= hi)
    if not mask.any():
        raise ValueError("Brak próbek w oknie baseline tej epoki.")
    offsets = x[mask].mean(axis=0)
    if not np.isfinite(offsets).all():
        raise ValueError("Nieprawidłowe próbki w oknie baseline.")
    return x - offsets[None, :], offsets
