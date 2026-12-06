"""Hiệu chỉnh khoảng dự báo (ops/calibration.py): CQR cửa sổ trượt + ACI."""
import numpy as np

from bloodcast.ops.calibration import conformal_q, run, serve


def test_conformal_q_finite_sample_level():
    scores = list(range(1, 11))                      # 10 điểm lệch: 1..10
    assert conformal_q(scores, 0.2) == 9             # k = ⌈11 × 0,8⌉ = 9 → điểm nhỏ thứ 9
    assert conformal_q(scores, 0.0) == 10            # k > n → điểm lớn nhất, không vô hạn
    assert conformal_q([], 0.2) == 0.0               # chưa có ngày nào: không nới


def test_serve_keeps_median_inside_and_lower_nonnegative():
    assert serve(5, 10, 15, 3) == (2, 18)
    assert serve(5, 10, 15, -20) == (10, 10)         # thu hẹp quá trung vị → dừng ở trung vị
    assert serve(1, 10, 15, 4) == (0, 19)            # cận dưới không âm


def _too_narrow(n, seed=0, shift_at=None):
    """Nhu cầu ~ N(50, 10); model báo khoảng 50 ± 5 (chỉ phủ ~38%), như model quá tự tin."""
    rng = np.random.default_rng(seed)
    y = rng.normal(50, 10, n)
    if shift_at is not None:
        y[shift_at:] += rng.normal(0, 10, n - shift_at)   # nửa sau dao động mạnh hơn
    raw = np.column_stack([np.full(n, 45.0), np.full(n, 50.0), np.full(n, 55.0)])
    return raw, y


def test_rolling_cqr_restores_nominal_coverage():
    raw, y = _too_narrow(2000)
    served, _, _ = run(raw, y, target_alpha=0.2, gamma=0.0, window=180)
    cov = np.mean((served[200:, 0] <= y[200:]) & (y[200:] <= served[200:, 1]))
    assert 0.76 <= cov <= 0.84, cov


def test_aci_tracks_target_after_a_shift_better_than_fixed_alpha():
    raw, y = _too_narrow(3000, shift_at=1500)
    cov = {}
    for g in (0.0, 0.02):
        served, _, _ = run(raw, y, target_alpha=0.2, gamma=g, window=365)
        tail = slice(1500, 1800)                    # 300 ngày ngay sau khi dao động tăng
        cov[g] = np.mean((served[tail, 0] <= y[tail]) & (y[tail] <= served[tail, 1]))
    assert abs(cov[0.02] - 0.8) < abs(cov[0.0] - 0.8), cov


def test_nan_days_do_not_update_state():
    raw, y = _too_narrow(50)
    y[10] = np.nan
    _, a1, s1 = run(raw, y, 0.2, 0.01, 100)
    assert len(s1) == 49 and np.isfinite(a1)
