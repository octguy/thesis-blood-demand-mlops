# Kết quả backtest — malaysia-donations

> File này được pipeline sinh tự động, không sửa tay.

- Nguồn dữ liệu: `malaysia_donations` (sha256 `f09e623054a2…`)
- Code: commit `48a22a9` · cấu hình `configs/malaysia.yaml`
- MLflow run: `bcfa5f91b8d3414ea8a6d693af1cf1a0`
- Test từ 2025-01-01, train lại mỗi 30 ngày


## Độ chính xác (dự báo 1 ngày tới)

`output`: `point` = dự báo điểm; `qX` = dự báo phân vị X (lượng đặt hàng). Với dự báo phân vị, MAE/bias không phải thước đo chính: xem pinball và coverage.

| series        | model             | output   |   n_test_days |     mae |    rmse |   bias |   mase |
|:--------------|:------------------|:---------|--------------:|--------:|--------:|-------:|-------:|
| donations_all | naive             | point    |           697 | 721.347 | 938.782 | -0.372 |  1.896 |
| donations_all | seasonal_naive    | point    |           697 | 338.752 | 524.747 |  1.019 |  0.89  |
| donations_all | moving_average_7  | point    |           697 | 507.949 | 660.265 |  0.974 |  1.335 |
| donations_all | gradient_boosting | point    |           697 | 241.712 | 352.466 |  4.27  |  0.635 |
| donations_o   | naive             | point    |           697 | 311.39  | 409.344 | -0.162 |  1.958 |
| donations_o   | seasonal_naive    | point    |           697 | 146.673 | 227.396 |  0.435 |  0.922 |
| donations_o   | moving_average_7  | point    |           697 | 221.774 | 289.733 |  0.464 |  1.394 |
| donations_o   | gradient_boosting | point    |           697 | 103.387 | 149.809 |  0.119 |  0.65  |
| donations_ab  | naive             | point    |           697 |  41.215 |  53.205 | -0.019 |  1.545 |
| donations_ab  | seasonal_naive    | point    |           697 |  26.1   |  37.506 | -0.003 |  0.979 |
| donations_ab  | moving_average_7  | point    |           697 |  30.153 |  38.47  |  0.015 |  1.131 |
| donations_ab  | gradient_boosting | point    |           697 |  17.829 |  24.289 |  0.07  |  0.669 |

## Kiểm tra dữ liệu

| name                            | level   | passed   | detail                                                    |
|:--------------------------------|:--------|:---------|:----------------------------------------------------------|
| schema                          | ERROR   | True     | đủ cột date, series, y                                    |
| series_present                  | ERROR   | True     | có đủ 3 chuỗi cần dự báo                                  |
| no_missing_values               | ERROR   | True     | 0 giá trị rỗng                                            |
| non_negative                    | ERROR   | True     | 0 giá trị âm                                              |
| unique_series_date              | ERROR   | True     | 0 dòng trùng (series, date)                               |
| continuous_dates[donations_all] | ERROR   | True     | 2006-01-01 → 2026-11-28, thiếu 0 ngày (cho phép tối đa 0) |
| continuous_dates[donations_o]   | ERROR   | True     | 2006-01-01 → 2026-11-28, thiếu 0 ngày (cho phép tối đa 0) |
| continuous_dates[donations_ab]  | ERROR   | True     | 2006-01-01 → 2026-11-28, thiếu 0 ngày (cho phép tối đa 0) |
| zero_share[donations_all]       | WARNING | True     | 0.1% số ngày bằng 0                                       |
| extreme_values[donations_all]   | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                          |
| zero_share[donations_o]         | WARNING | True     | 0.1% số ngày bằng 0                                       |
| extreme_values[donations_o]     | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                          |
| zero_share[donations_ab]        | WARNING | True     | 0.3% số ngày bằng 0                                       |
| extreme_values[donations_ab]    | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                          |
