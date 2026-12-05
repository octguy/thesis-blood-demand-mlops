"""Sinh nhật ký cấp phát GIẢ theo data contract của bệnh viện (src/bloodcast/hospital.py).

Mọi con số ở đây là tự đặt, KHÔNG lấy từ bệnh viện nào. Mục đích: chạy thử loader, kiểm tra và pipeline
từ đầu đến cuối trước khi có dữ liệu thật, mà không cần cho công cụ AI đọc dữ liệu thật.

Cách sinh (mỗi chế phẩm × nhóm máu, từng ngày nghiệp vụ):
- Số lần cấp phát: phân phối negative binomial; ít hơn cuối tuần và quanh Tết; dao động nhẹ theo năm.
- Mỗi lần cấp phát 1–3 túi, vào một thời điểm ngẫu nhiên trong ngày nghiệp vụ (tính từ giờ chốt).
- Trả về: mỗi túi có xác suất `return_rate` được trả lại sau 2–48 giờ. Dòng trả ghi thời điểm trả
  (returns_booked_on: return_date). Lần trả rơi sau ngày cuối thì bỏ.
- row_unit "quantity": một dòng cho mỗi lần cấp phát / trả, có cột quantity.
  row_unit "bag": tách thành một dòng cho mỗi túi, không có cột quantity.

Chế độ thứ hai, `anchored` (--anchor-zenodo): TỔNG số túi mỗi ngày lấy từ nhu cầu tiểu cầu THẬT của Zenodo
(2016–2019), chỉ phần chia theo chế phẩm, nhóm máu, giờ, cỡ lần cấp phát và túi trả về là giả. Dùng để dựng
toàn bộ hệ thống trên nhật ký có dao động thật; khi có nhật ký thật thì thay file và train lại (tài liệu 17).

Mỗi file sinh ra có kèm `<tên>.provenance.json` (sha256), loader công khai `simulated_log` chỉ nhận file có giấy này.

Chạy:  .venv/bin/python -m bloodcast.synthetic_hospital --out data/synthetic/hospital_log.csv
       .venv/bin/python -m bloodcast.synthetic_hospital --out data/simulated/zenodo_log.csv \
           --anchor-zenodo data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .hospital import ABO, BASE_COLUMNS, BOOK_COLUMNS, RH, business_day

# Tất cả là số tự đặt
MEAN_DAILY_BAGS = {"RBC": 40.0, "FFP": 15.0, "PLT_APH": 4.0, "PLT_POOL": 3.0, "CRYO": 2.0, "WB": 1.0}
BAGS_PER_REQUEST = (1, 2, 3)                                         # trung bình 2 túi mỗi lần
ABO_SHARE = {"O": 0.45, "B": 0.28, "A": 0.21, "AB": 0.06}
RH_NEG_SHARE = 0.01
WEEKDAY_FACTOR = np.array([1.1, 1.1, 1.1, 1.1, 1.1, 0.7, 0.5])     # thứ Hai → Chủ nhật
TET_WINDOWS = [("2024-02-08", "2024-02-14"), ("2025-01-25", "2025-02-02"), ("2026-02-14", "2026-02-22")]
RETURN_RATE = {"RBC": 0.3, "FFP": 0.3, "CRYO": 0.3, "WB": 0.3, "PLT_APH": 0.05, "PLT_POOL": 0.05}


def generate(start: str = "2024-01-01", days: int = 730, seed: int = 0, row_unit: str = "quantity",
             day_cutoff: str = "07:00", dispersion: float = 5.0, blank_rate: float = 0.0) -> pd.DataFrame:
    """Trả về nhật ký đúng contract (mọi cột là chuỗi, như đọc từ file xuất ra).

    File phủ các ngày nghiệp vụ start → start + days − 1; khai báo coverage tương ứng trong cấu hình.
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=days, freq="D")
    season = 1 + 0.1 * np.sin(2 * np.pi * dates.day_of_year / 365.25)
    tet = np.ones(days)
    for a, b in TET_WINDOWS:
        tet[(dates >= a) & (dates <= b)] = 0.5
    base = WEEKDAY_FACTOR[dates.day_of_week] * season * tet
    h, m = map(int, day_cutoff.split(":"))
    day_start = dates + pd.Timedelta(hours=h, minutes=m)
    end_time = day_start[-1] + pd.Timedelta(days=1)
    mean_bags = np.mean(BAGS_PER_REQUEST)

    frames = []
    for product, mean in MEAN_DAILY_BAGS.items():
        for abo in ABO:
            for rh in RH:
                share = ABO_SHARE[abo] * (RH_NEG_SHARE if rh == "NEG" else 1 - RH_NEG_SHARE)
                mu = mean * share * base / mean_bags                         # số lần cấp phát trung bình
                n_req = rng.negative_binomial(dispersion, dispersion / (dispersion + mu))
                day_idx = np.repeat(np.arange(days), n_req)
                qty = rng.choice(BAGS_PER_REQUEST, size=len(day_idx))
                t_issue = day_start[day_idx] + pd.to_timedelta(rng.uniform(0, 86400, len(day_idx)), unit="s")
                back = rng.binomial(qty, RETURN_RATE[product])
                has = back > 0
                t_return = t_issue[has] + pd.to_timedelta(rng.uniform(2, 48, int(has.sum())), unit="h")
                keep = t_return < end_time
                frames.append(pd.DataFrame({"event_time": t_issue, "event_type": "ISSUE", "quantity": qty}))
                frames.append(pd.DataFrame({"event_time": t_return[keep], "event_type": "RETURN",
                                            "quantity": back[has][keep]}))
                for f in frames[-2:]:
                    f["product"], f["abo"], f["rh"] = product, abo, rh
    return _finish(frames, dates, day_cutoff, row_unit, rng, blank_rate)


def _finish(frames: list[pd.DataFrame], dates: pd.DatetimeIndex, day_cutoff: str, row_unit: str,
            rng: np.random.Generator, blank_rate: float) -> pd.DataFrame:
    """Gộp các sự kiện, làm tròn phút, đổi sang đúng dạng file của contract (mọi cột là chuỗi)."""
    log = pd.concat(frames, ignore_index=True).sort_values("event_time", kind="stable")
    log["event_time"] = log["event_time"].dt.floor("min")
    log = log[business_day(log["event_time"], day_cutoff) <= dates[-1]]      # sau khi làm tròn phút
    if row_unit == "bag":
        log = log.loc[log.index.repeat(log["quantity"])]
        out = log[BASE_COLUMNS]
    elif row_unit == "quantity":
        out = log[BASE_COLUMNS + ["quantity"]]
    else:
        raise ValueError(f"row_unit {row_unit!r}")
    out = out.assign(event_time=out["event_time"].dt.strftime("%Y-%m-%d %H:%M")).astype(str).reset_index(drop=True)
    if blank_rate > 0:
        if row_unit != "quantity":
            raise ValueError("blank_rate chỉ dùng với row_unit quantity")
        out["quantity"] = out["quantity"].mask(rng.random(len(out)) < blank_rate, "")
    return out


def anchored(daily_units: pd.Series, seed: int = 0, row_unit: str = "quantity", day_cutoff: str = "07:00",
             scale: float = 1.0) -> pd.DataFrame:
    """Nhật ký đúng contract, với TỔNG số túi xuất của mỗi ngày nghiệp vụ lấy từ một chuỗi THẬT.

    daily_units: số đơn vị theo ngày (index là ngày liên tục, không thiếu), ví dụ nhu cầu tiểu cầu Zenodo.
    Mỗi ngày: round(scale × số thật) túi được chia ngẫu nhiên (multinomial) theo tỷ lệ chế phẩm
    (MEAN_DAILY_BAGS) và nhóm máu (ABO_SHARE, RH_NEG_SHARE), rồi cắt thành các lần cấp phát 1–3 túi,
    mỗi lần vào một thời điểm ngẫu nhiên trong ngày nghiệp vụ. Trả về như `generate`.
    Thật: số túi mỗi ngày (dao động theo thứ, lễ, xu hướng, ngày đột biến). Giả: chế phẩm, nhóm máu,
    giờ, cỡ mỗi lần cấp phát, túi trả về.
    """
    y = daily_units.sort_index().astype(float)
    dates = pd.DatetimeIndex(y.index)
    if y.isna().any() or len(pd.date_range(dates[0], dates[-1], freq="D")) != len(dates):
        raise ValueError("daily_units phải đủ mọi ngày, không có giá trị rỗng (điền ngày thiếu trước)")
    units = np.round(y.to_numpy() * scale).astype(int)
    groups = [(p, a, r, share * ABO_SHARE[a] * (RH_NEG_SHARE if r == "NEG" else 1 - RH_NEG_SHARE))
              for p, share in _product_shares().items() for a in ABO for r in RH]
    probs = np.array([g[3] for g in groups])
    rng = np.random.default_rng(seed)
    counts = np.stack([rng.multinomial(n, probs / probs.sum()) for n in units])      # ngày × nhóm

    h, m = map(int, day_cutoff.split(":"))
    day_start = dates + pd.Timedelta(hours=h, minutes=m)
    end_time = day_start[-1] + pd.Timedelta(days=1)
    frames = []
    for g, (product, abo, rh, _) in enumerate(groups):
        day_idx, qty = [], []
        for d in np.flatnonzero(counts[:, g]):
            n = counts[d, g]
            sizes = rng.choice(BAGS_PER_REQUEST, size=n)
            cs = np.cumsum(sizes)
            k = int(np.searchsorted(cs, n))           # lần cấp phát cuối làm tổng ≥ n
            sizes = sizes[:k + 1].copy()
            sizes[-1] -= cs[k] - n                    # cắt bớt để tổng đúng bằng n
            day_idx.extend([d] * len(sizes))
            qty.extend(sizes)
        day_idx, qty = np.array(day_idx, dtype=int), np.array(qty, dtype=int)
        t_issue = day_start[day_idx] + pd.to_timedelta(rng.uniform(0, 86400, len(day_idx)), unit="s")
        back = rng.binomial(qty, RETURN_RATE[product])
        has = back > 0
        t_return = t_issue[has] + pd.to_timedelta(rng.uniform(2, 48, int(has.sum())), unit="h")
        keep = t_return < end_time
        frames.append(pd.DataFrame({"event_time": t_issue, "event_type": "ISSUE", "quantity": qty}))
        frames.append(pd.DataFrame({"event_time": t_return[keep], "event_type": "RETURN",
                                    "quantity": back[has][keep]}))
        for f in frames[-2:]:
            f["product"], f["abo"], f["rh"] = product, abo, rh
    return _finish(frames, dates, day_cutoff, row_unit, rng, 0.0)


def _product_shares() -> dict[str, float]:
    total = sum(MEAN_DAILY_BAGS.values())
    return {p: v / total for p, v in MEAN_DAILY_BAGS.items()}


def to_book(log: pd.DataFrame) -> pd.DataFrame:
    """Profile `book` (contract 0.3, has_abo/has_returns = false): chỉ giữ những gì sổ viết tay chép được
    theo phạm vi OCR đã chốt (ngày giờ, chế phẩm, số lượng). Bỏ dòng trả về và cột nhóm máu."""
    keep = BOOK_COLUMNS + (["quantity"] if "quantity" in log.columns else [])
    return log.loc[log["event_type"] == "ISSUE", keep].reset_index(drop=True)


NOISE_KINDS = {
    "blank": "ô số lượng để trống (đọc không ra): ngày đó của chế phẩm đó thành không biết",
    "dup": "một dòng bị chép hai lần: KHÔNG phát hiện được bằng contract, chỉ thấy trong ghi chú 'dòng giống hệt'",
    "outside": "gõ sai năm, thời điểm nằm ngoài khoảng khai báo: contract dừng",
    "product": "đọc sai mã chế phẩm: contract dừng",
}


def parse_noise(spec: str | None) -> dict[str, int]:
    """'blank=20,dup=5' → {'blank': 20, 'dup': 5}. Số là số ô/dòng bị làm hỏng."""
    out = {}
    for part in filter(None, (spec or "").split(",")):
        k, v = part.split("=")
        if k.strip() not in NOISE_KINDS:
            raise ValueError(f"loại nhiễu {k!r} không có; chọn trong {sorted(NOISE_KINDS)}")
        out[k.strip()] = int(v)
    return out


def add_transcription_noise(log: pd.DataFrame, noise: dict[str, int], seed: int = 0) -> tuple[pd.DataFrame, list[str]]:
    """Mô phỏng lỗi chép sổ (loại lỗi lấy từ thử nghiệm OCR, số lượng tự đặt). Trả về (nhật ký, mô tả lỗi đã cài)."""
    rng = np.random.default_rng(seed + 1)
    log = log.copy()
    issues = log.index[log["event_type"] == "ISSUE"] if "event_type" in log else log.index
    done = []
    if noise.get("blank"):
        if "quantity" not in log:
            raise ValueError("nhiễu blank cần row_unit quantity")
        rows = rng.choice(issues, noise["blank"], replace=False)
        log.loc[rows, "quantity"] = ""
        done.append(f"blank: {len(rows)} ô số lượng trống")
    if noise.get("product"):
        rows = rng.choice(issues, noise["product"], replace=False)
        log.loc[rows, "product"] = log.loc[rows, "product"].map(_misread)
        done.append(f"product: {len(rows)} mã chế phẩm đọc sai")
    if noise.get("outside"):
        rows = rng.choice(issues, noise["outside"], replace=False)
        log.loc[rows, "event_time"] = "2099" + log.loc[rows, "event_time"].str[4:]
        done.append(f"outside: {len(rows)} thời điểm sai năm")
    if noise.get("dup"):
        rows = rng.choice(issues, noise["dup"], replace=False)
        log = pd.concat([log, log.loc[rows]]).sort_index(kind="stable").reset_index(drop=True)
        done.append(f"dup: {len(rows)} dòng chép hai lần")
    return log, done


def _misread(code: str) -> str:
    """Nhầm ký tự hay gặp khi đọc chữ viết tay / OCR: O→0, B→8, P→F; luôn làm đổi mã."""
    for a, b in (("O", "0"), ("B", "8"), ("P", "F")):
        if a in code:
            return code.replace(a, b, 1)
    return code + "?"


def zenodo_daily(path: str, series: str = "platelet_total") -> tuple[pd.Series, list[str]]:
    """Chuỗi theo ngày của Zenodo, ngày thiếu được điền bằng cùng thứ tuần trước (như pipeline).

    Trả về (chuỗi đã điền, danh sách ngày đã điền dạng YYYY-MM-DD). Các ngày này được ghi vào
    provenance (`unscored_days`) để pipeline không chấm điểm dự báo trên số do chính ta điền.
    """
    from .sources import load
    data = load({"name": "zenodo_platelet", "path": path, "start_date": "2016-01-01"})
    y = data.demand[data.demand["series"] == series].set_index("date")["y"].sort_index().asfreq("D")
    filled = [d.date().isoformat() for d in y.index[y.isna()]]
    return y.fillna(y.shift(7)).ffill(), filled


def write_provenance(csv_path: Path, info: dict) -> Path:
    """Ghi file đi kèm `<tên>.provenance.json` có sha256 của nhật ký. Loader `simulated_log` chỉ nhận
    file có giấy này và sha256 khớp, để không ai vô tình đưa nhật ký THẬT vào nguồn công khai."""
    import hashlib
    import json
    sha = hashlib.sha256(Path(csv_path).read_bytes()).hexdigest()
    side = Path(f"{csv_path}.provenance.json")
    side.write_text(json.dumps({**info, "sha256": sha}, indent=2, ensure_ascii=False), encoding="utf-8")
    return side


def main() -> None:
    p = argparse.ArgumentParser(description="Sinh nhật ký cấp phát giả theo data contract của bệnh viện")
    p.add_argument("--out", required=True)
    p.add_argument("--start", default="2024-01-01")
    p.add_argument("--days", type=int, default=730)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--row-unit", choices=["quantity", "bag"], default="quantity")
    p.add_argument("--day-cutoff", default="07:00")
    p.add_argument("--blank-rate", type=float, default=0.0)
    p.add_argument("--anchor-zenodo", metavar="CSV",
                   help="lấy tổng số túi mỗi ngày từ nhu cầu tiểu cầu THẬT của Zenodo (bỏ qua --start/--days)")
    p.add_argument("--scale", type=float, default=1.0, help="nhân số túi mỗi ngày (chỉ dùng với --anchor-zenodo)")
    p.add_argument("--profile", choices=["full", "book"], default="full",
                   help="full: contract đủ cột (0.2); book: như sổ viết tay, không nhóm máu, không trả về (0.3)")
    p.add_argument("--noise", default="", help=f"lỗi chép sổ cài vào, ví dụ blank=20,dup=5; loại: {sorted(NOISE_KINDS)}")
    a = p.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.anchor_zenodo:
        daily, unscored = zenodo_daily(a.anchor_zenodo)
        df = anchored(daily, a.seed, a.row_unit, a.day_cutoff, a.scale)
        start, last = daily.index[0].date(), daily.index[-1].date()
        notes = [f"Zenodo platelet_total: {len(unscored)} ngày thiếu được điền bằng cùng thứ tuần trước "
                 f"(không chấm điểm): {unscored}"]
    else:
        df = generate(a.start, a.days, a.seed, a.row_unit, a.day_cutoff, blank_rate=a.blank_rate)
        start, last, notes, unscored = a.start, (pd.Timestamp(a.start) + pd.Timedelta(days=a.days - 1)).date(), [], []
    if a.profile == "book":
        df = to_book(df)
    df, injected = add_transcription_noise(df, parse_noise(a.noise), a.seed)
    notes += [f"Lỗi chép sổ cài vào: {x}" for x in injected]
    df.to_csv(out, index=False, encoding="utf-8")
    side = write_provenance(out, {
        "generator": "bloodcast.synthetic_hospital", "anchor": "zenodo_platelet" if a.anchor_zenodo else None,
        "scale": a.scale, "seed": a.seed, "row_unit": a.row_unit, "day_cutoff_local": a.day_cutoff,
        "profile": a.profile, "noise": parse_noise(a.noise),
        "coverage_start": str(start), "coverage_end": str(last), "unscored_days": unscored, "notes": notes})
    for n in notes:
        print("[synthetic]", n)
    print(f"[synthetic] {len(df)} dòng ({a.row_unit}), ngày nghiệp vụ {start} → {last}, "
          f"giờ chốt {a.day_cutoff} → {out} (+ {side.name})")


if __name__ == "__main__":
    main()
