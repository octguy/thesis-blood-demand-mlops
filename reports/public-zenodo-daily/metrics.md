# Kết quả backtest — public-zenodo-daily

> File này được pipeline sinh tự động, không sửa tay.

- Nguồn dữ liệu: `zenodo_platelet` (sha256 `31bb59b343dd…`)
- Code: commit `207d128` · cấu hình `configs/public/zenodo_daily.yaml`
- MLflow run: `7be9802554a148679a915bcd10e47f71`
- Test từ 2019-01-01, train lại mỗi 30 ngày
- Feature ngày lễ: 12 đợt nghỉ từ `configs/holidays_cn.yaml`

- Dựng lại ngày 2016-01-01 → 2019-12-31 (1460 dòng), khớp 100% với cột thứ (đã sửa tên lệch), tháng, năm trong file.
- Ngày không có trong file: ['2019-03-01'].

## Độ chính xác (dự báo 1 ngày tới)

`output`: `point` = dự báo điểm; `qX` = dự báo phân vị X (lượng đặt hàng). Với dự báo phân vị, MAE/bias không phải thước đo chính: xem pinball và coverage.

| series             | model                 | output   |   n_test_days |    mae |   rmse |    bias |   mase |   wape |   pinball |   coverage |
|:-------------------|:----------------------|:---------|--------------:|-------:|-------:|--------:|-------:|-------:|----------:|-----------:|
| platelet_total     | naive                 | point    |           364 | 16.912 | 23.866 |  -0.11  |  0.964 |  0.205 |           |            |
| platelet_total     | seasonal_naive        | point    |           364 | 21.739 | 30.426 |  -0.173 |  1.239 |  0.263 |           |            |
| platelet_total     | moving_average_7      | point    |           364 | 15.94  | 22.95  |  -0.144 |  0.909 |  0.193 |           |            |
| platelet_total     | ets                   | point    |           364 | 14.877 | 21.176 |  -0.145 |  0.848 |  0.18  |           |            |
| platelet_total     | gradient_boosting     | point    |           364 | 15.043 | 20.686 |  -2.646 |  0.857 |  0.182 |           |            |
| platelet_total     | gradient_boosting_q10 | q0.10    |           364 | 22.529 | 29.279 | -20.512 |  1.284 |  0.273 |     3.06  |      0.118 |
| platelet_total     | gradient_boosting_q50 | q0.50    |           364 | 14.807 | 21.011 |  -4.571 |  0.844 |  0.179 |     7.403 |      0.426 |
| platelet_total     | gradient_boosting_q90 | q0.90    |           364 | 19.592 | 24.735 |  13.577 |  1.117 |  0.237 |     4.365 |      0.808 |
| platelet_total     | moving_average_7_q10  | q0.10    |           364 | 25.513 | 31.587 | -21.665 |  1.454 |  0.309 |     4.09  |      0.124 |
| platelet_total     | moving_average_7_q90  | q0.90    |           364 | 27.404 | 33.022 |  23.74  |  1.562 |  0.332 |     4.206 |      0.885 |
| platelet_emergency | naive                 | point    |           364 |  1.495 |  2.209 |   0     |  1.293 |  1.225 |           |            |
| platelet_emergency | seasonal_naive        | point    |           364 |  1.525 |  2.227 |  -0.019 |  1.319 |  1.25  |           |            |
| platelet_emergency | moving_average_7      | point    |           364 |  1.276 |  1.736 |  -0.012 |  1.104 |  1.046 |           |            |
| platelet_emergency | ets                   | point    |           364 |  1.246 |  1.674 |  -0.031 |  1.078 |  1.021 |           |            |
| platelet_emergency | gradient_boosting     | point    |           364 |  1.469 |  1.914 |   0.255 |  1.271 |  1.204 |           |            |
| platelet_emergency | gradient_boosting_q10 | q0.10    |           364 |  1.22  |  2.066 |  -1.22  |  1.056 |  1     |     0.122 |      0.473 |
| platelet_emergency | gradient_boosting_q50 | q0.50    |           364 |  1.22  |  2.066 |  -1.22  |  1.056 |  1     |     0.61  |      0.473 |
| platelet_emergency | gradient_boosting_q90 | q0.90    |           364 |  2.183 |  2.489 |   1.658 |  1.889 |  1.79  |     0.428 |      0.857 |
| platelet_emergency | moving_average_7_q10  | q0.10    |           364 |  1.198 |  2.023 |  -1.135 |  1.036 |  0.982 |     0.145 |      0.478 |
| platelet_emergency | moving_average_7_q90  | q0.90    |           364 |  2.679 |  2.936 |   2.365 |  2.318 |  2.196 |     0.393 |      0.907 |
| platelet_regular   | naive                 | point    |           364 | 16.604 | 23.581 |  -0.11  |  0.953 |  0.204 |           |            |
| platelet_regular   | seasonal_naive        | point    |           364 | 21.286 | 30.109 |  -0.154 |  1.222 |  0.262 |           |            |
| platelet_regular   | moving_average_7      | point    |           364 | 15.708 | 22.705 |  -0.131 |  0.902 |  0.193 |           |            |
| platelet_regular   | ets                   | point    |           364 | 14.644 | 20.975 |  -0.124 |  0.841 |  0.18  |           |            |
| platelet_regular   | gradient_boosting     | point    |           364 | 15.04  | 20.159 |  -2.544 |  0.864 |  0.185 |           |            |
| platelet_regular   | gradient_boosting_q10 | q0.10    |           364 | 22.258 | 28.876 | -20.288 |  1.278 |  0.274 |     3.014 |      0.121 |
| platelet_regular   | gradient_boosting_q50 | q0.50    |           364 | 14.42  | 20.242 |  -4.24  |  0.828 |  0.177 |     7.21  |      0.431 |
| platelet_regular   | gradient_boosting_q90 | q0.90    |           364 | 19.027 | 24.052 |  12.883 |  1.093 |  0.234 |     4.36  |      0.791 |
| platelet_regular   | moving_average_7_q10  | q0.10    |           364 | 25.015 | 31.043 | -21.139 |  1.436 |  0.308 |     4.052 |      0.121 |
| platelet_regular   | moving_average_7_q90  | q0.90    |           364 | 27.397 | 32.952 |  23.869 |  1.573 |  0.337 |     4.151 |      0.882 |

## Khoảng dự báo

Khoảng [phân vị dưới, phân vị trên]. Tốt khi `coverage` gần `nominal` và `width` hẹp; `interval_score` (điểm Winkler) gộp cả hai, nhỏ hơn là tốt hơn. `crossed`: số ngày hai đầu bị ngược.

| series             | range                | lower                 | upper                 |   nominal |   coverage |   width |   interval_score |   crossed |
|:-------------------|:---------------------|:----------------------|:----------------------|----------:|-----------:|--------:|-----------------:|----------:|
| platelet_total     | gradient_boosting_80 | gradient_boosting_q10 | gradient_boosting_q90 |       0.8 |      0.69  |  34.089 |           74.248 |         0 |
| platelet_emergency | gradient_boosting_80 | gradient_boosting_q10 | gradient_boosting_q90 |       0.8 |      0.857 |   2.878 |            5.504 |         0 |
| platelet_regular   | gradient_boosting_80 | gradient_boosting_q10 | gradient_boosting_q90 |       0.8 |      0.67  |  33.171 |           73.74  |         0 |
| platelet_total     | moving_average_7_80  | moving_average_7_q10  | moving_average_7_q90  |       0.8 |      0.761 |  45.405 |           82.966 |         0 |
| platelet_emergency | moving_average_7_80  | moving_average_7_q10  | moving_average_7_q90  |       0.8 |      0.854 |   3.5   |            5.383 |         0 |
| platelet_regular   | moving_average_7_80  | moving_average_7_q10  | moving_average_7_q90  |       0.8 |      0.761 |  45.008 |           82.03  |         0 |

## Kiểm tra dữ liệu

| name                                 | level   | passed   | detail                                                                       |
|:-------------------------------------|:--------|:---------|:-----------------------------------------------------------------------------|
| schema                               | ERROR   | True     | đủ cột date, series, y                                                       |
| series_present                       | ERROR   | True     | có đủ 3 chuỗi cần dự báo                                                     |
| unknown_values                       | WARNING | True     | 0 giá trị không biết (rỗng), tính như ngày thiếu ở kiểm tra continuous_dates |
| non_negative                         | ERROR   | True     | 0 giá trị âm                                                                 |
| unique_series_date                   | ERROR   | True     | 0 dòng trùng (series, date)                                                  |
| continuous_dates[platelet_total]     | ERROR   | True     | 2016-01-01 → 2019-12-31, thiếu 1 ngày (cho phép tối đa 1)                    |
| continuous_dates[platelet_emergency] | ERROR   | True     | 2016-01-01 → 2019-12-31, thiếu 1 ngày (cho phép tối đa 1)                    |
| continuous_dates[platelet_regular]   | ERROR   | True     | 2016-01-01 → 2019-12-31, thiếu 1 ngày (cho phép tối đa 1)                    |
| zero_share[platelet_total]           | WARNING | True     | 0.0% số ngày bằng 0                                                          |
| extreme_values[platelet_total]       | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                                             |
| zero_share[platelet_emergency]       | WARNING | False    | 55.9% số ngày bằng 0 (chuỗi thưa, MAPE không dùng được)                      |
| extreme_values[platelet_emergency]   | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                                             |
| zero_share[platelet_regular]         | WARNING | True     | 0.0% số ngày bằng 0                                                          |
| extreme_values[platelet_regular]     | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                                             |
| exog_no_missing                      | ERROR   | True     | 0 giá trị rỗng trong biến ngoại sinh                                         |
