"""Cách chấm điểm dự báo trong vòng lặp vận hành. Điểm càng NHỎ càng tốt.

Mọi chỗ cần so sánh hai model trong vòng lặp (giám sát hằng ngày, quality gate, shadow, mức tham chiếu) đều gọi
cùng một scorer, nên các quyết định dùng chung một thước đo.

Điểm = pinball loss trung bình trên các phân vị của dự báo (mặc định 0,1 / 0,5 / 0,9), đơn vị là TÚI.
Vì sao chọn điểm này:
- Hệ thống trả về một dự báo chính (trung vị) kèm khoảng dự báo 80%, nên điểm phải chấm cả hai. MAE chỉ chấm
  dự báo chính; độ phủ (coverage) chỉ chấm khoảng và có thể "thắng" bằng một khoảng thật rộng.
- Pinball loss là quy tắc chấm điểm đúng (proper scoring rule) cho dự báo phân vị: model chỉ đạt điểm tốt nhất
  khi báo đúng phân vị thật của nhu cầu (Gneiting & Raftery 2007). Trung bình trên nhiều phân vị tỷ lệ với một xấp xỉ của CRPS
  (CRPS = 2 × tích phân pinball loss trên mọi phân vị).
- Ở phân vị 0,5, pinball loss bằng nửa sai số tuyệt đối của trung vị, nên điểm đọc được theo đơn vị của dữ liệu
  (túi với sổ bệnh viện; Zenodo không ghi đơn vị).
- Không cần giả định chi phí thiếu / dư. Công thức chi phí của bài báo gốc trên Zenodo dùng hệ số do tác giả
  tự đặt, không đo được từ dữ liệu, nên không dùng để chọn model.
Độ phủ của khoảng dự báo được giám sát riêng (quy tắc coverage_too_low), không gộp vào điểm.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..evaluate import pinball_daily


class QuantileScore:
    name, key, label, rule = (
        "mean_pinball",
        "pinball",
        "Pinball TB các phân vị",
        "error_too_high",
    )

    def __init__(self, actual: pd.Series, quantiles: list[float], unit: str = "đơn vị"):
        self.actual = actual  # số thực tế theo ngày
        self.q = np.asarray(quantiles, dtype=float)
        self.unit = unit  # chỉ để hiển thị

    def _loss(self, y: np.ndarray, preds: np.ndarray) -> np.ndarray:
        """y: (n,), preds: (n, số phân vị) → điểm mỗi ngày (n,)."""
        return pinball_daily(y, preds, self.q)

    def day(self, preds, date) -> float:
        return float(
            self._loss(
                np.array([float(self.actual[date])]),
                np.asarray(preds, dtype=float)[None, :],
            )[0]
        )

    def period(self, preds: pd.DataFrame) -> float:
        """Điểm trung bình mỗi ngày; `preds` có index là ngày, mỗi cột là một phân vị (tăng dần)."""
        y = self.actual.reindex(preds.index).to_numpy(dtype=float)
        return float(np.mean(self._loss(y, preds.to_numpy(dtype=float))))

    def covered(self, lower: float, upper: float, date) -> int:
        """1 nếu số thực tế nằm trong khoảng dự báo [lower, upper]."""
        return int(lower <= float(self.actual[date]) <= upper)

    @staticmethod
    def fmt(value: float) -> float:
        return round(value, 3)
