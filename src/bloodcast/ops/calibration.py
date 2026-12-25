"""Hiệu chỉnh khoảng dự báo khi phục vụ (serving), không đụng tới model.

Vấn đề đo được: khoảng 80% của model phân vị chỉ chứa số thật ở 64% số ngày năm validation 2018 và 68% trong
backtest 2019, tức là quá hẹp. Cách sửa ở đây có căn cứ trong tài liệu:

- Conformalized quantile regression (CQR, Romano, Patterson & Candès 2019): với mỗi ngày đã biết số thật, tính
  điểm lệch s = max(cận dưới − y, y − cận trên) (âm nếu y nằm trong khoảng). Nới (hoặc thu) cả hai cận một
  lượng Q = phân vị (1 − α) của các điểm lệch gần đây. Ở đây dùng cửa sổ trượt `window_days` ngày gần nhất
  thay cho một tập calibration cố định, vì dữ liệu đến theo thời gian.
- Adaptive conformal inference (ACI, Gibbs & Candès 2021): dữ liệu theo thời gian không hoán đổi được (nhu cầu
  tăng dần, mùa vụ), nên α được chỉnh mỗi ngày: α ← α + γ (α_mục_tiêu − lỗi), với lỗi = 1 nếu số thật rơi ra
  ngoài khoảng ĐÃ PHỤC VỤ. Trượt nhiều thì α giảm → khoảng rộng ra, và ngược lại. γ = 0 là CQR cửa sổ trượt.

Hai bảo đảm về độ phủ trong các bài báo KHÔNG áp dụng cho cách làm ở đây (docs/giao-thuc-2019-v2.md, điểm 54):
- Bảo đảm của CQR cần dữ liệu hoán đổi được. Cửa sổ trượt trên chuỗi thời gian không có điều kiện đó.
- Bảo đảm dài hạn của ACI cần γ > 0 và khoảng vô hạn khi α ≤ 0. Ở đây khi α ≤ 0 lấy điểm lệch lớn nhất trong cửa sổ,
  để khoảng hữu hạn và hiển thị được; với γ = 0 thì α không hề được chỉnh.
Độ phủ thật vì vậy phải đo trên dữ liệu. Cách chỉnh chỉ nhắm tới tổng tỷ lệ nằm trong khoảng, không nhắm tới tỷ lệ
mỗi phía. Cận dưới không âm và hai cận không vượt qua trung vị.

So sánh các model và chạy bóng dùng phân vị gốc của model. Nhưng ở chính sách C, cảnh báo đếm số ngày nhu cầu vượt
cận trên ĐÃ PHỤC VỤ, và cảnh báo mở một lần so sánh. Vì vậy hiệu chỉnh có thể làm đổi việc có so sánh hay không và
so vào ngày nào, rồi qua đó đổi model được dùng.
"""

from __future__ import annotations

import numpy as np


def conformal_q(scores: list[float], alpha: float) -> float:
    """Lượng nới Q: điểm lệch nhỏ thứ k, k = ⌈(n+1)(1−α)⌉ (phân vị hữu hạn mẫu của split conformal)."""
    n = len(scores)
    if n == 0:
        return 0.0
    k = int(np.ceil((n + 1) * (1 - alpha)))
    return float(np.sort(scores)[min(max(k, 1), n) - 1])


def serve(lower: float, median: float, upper: float, q: float) -> tuple[float, float]:
    """Khoảng phục vụ: nới hai cận một lượng q, giữ trung vị nằm trong khoảng và cận dưới không âm."""
    return max(0.0, min(lower - q, median)), max(upper + q, median)


def update(
    alpha_t: float,
    scores: list[float],
    y: float,
    raw_lower: float,
    raw_upper: float,
    served_lower: float,
    served_upper: float,
    target_alpha: float,
    gamma: float,
    window: int,
) -> tuple[float, list[float]]:
    """Sau khi biết số thật y của một ngày: chỉnh α (ACI) và thêm điểm lệch của khoảng GỐC vào cửa sổ."""
    err = float(not (served_lower <= y <= served_upper))
    alpha_t = alpha_t + gamma * (target_alpha - err)
    scores = (list(scores) + [max(raw_lower - y, y - raw_upper)])[-window:]
    return alpha_t, scores


def run(
    raw: "np.ndarray",
    y: "np.ndarray",
    target_alpha: float,
    gamma: float,
    window: int,
    alpha_t: float | None = None,
    scores: list[float] | None = None,
):
    """Chạy tuần tự qua các ngày (dùng cho bootstrap và phân tích offline).

    raw: (n, 3) = cận dưới, trung vị, cận trên của model; y: (n,) số thật (NaN = ngày không chấm, bỏ qua cập nhật).
    Trả về (khoảng phục vụ (n, 2), α cuối, cửa sổ điểm lệch cuối).
    """
    alpha_t = target_alpha if alpha_t is None else alpha_t
    scores = [] if scores is None else list(scores)
    out = np.empty((len(raw), 2))
    for i, (lo, med, hi) in enumerate(raw):
        out[i] = serve(lo, med, hi, conformal_q(scores, alpha_t))
        if not np.isnan(y[i]):
            alpha_t, scores = update(
                alpha_t,
                scores,
                y[i],
                lo,
                hi,
                out[i, 0],
                out[i, 1],
                target_alpha,
                gamma,
                window,
            )
    return out, alpha_t, scores
