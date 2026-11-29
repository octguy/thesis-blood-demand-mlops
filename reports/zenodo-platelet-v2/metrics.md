# Kết quả backtest — zenodo-platelet-v2

> File này được pipeline sinh tự động, không sửa tay.

- Nguồn dữ liệu: `zenodo_platelet` (sha256 `31bb59b343dd…`)
- Code: commit `48a22a9` · cấu hình `configs/zenodo_v2.yaml`
- MLflow run: `35a05fb1f7f74e37b6b5e5aca1cd9311`
- Test từ 2019-01-01, train lại mỗi 30 ngày
- Feature ngày lễ: 12 đợt nghỉ từ `configs/holidays_cn.yaml`
- Critical ratio = 500 / (500 + 200) = **0.714** (phân vị dùng cho model đặt hàng)
- Phân vị rẻ nhất trên năm validation: **0.8** (dùng cho model có `quantile: validation`)

- Dựng lại ngày 2016-01-01 → 2019-12-31 (1460 dòng), khớp 100% với cột thứ (đã sửa tên lệch), tháng, năm trong file.
- Ngày không có trong file: ['2019-03-01'].

## Độ chính xác (dự báo 1 ngày tới)

`output`: `point` = dự báo điểm; `qX` = dự báo phân vị X (lượng đặt hàng). Với dự báo phân vị, MAE/bias không phải thước đo chính: xem pinball và coverage.

| series             | model                   | output   |   n_test_days |    mae |   rmse |   bias |   mase |   pinball |   coverage |
|:-------------------|:------------------------|:---------|--------------:|-------:|-------:|-------:|-------:|----------:|-----------:|
| platelet_total     | naive                   | point    |           364 | 16.912 | 23.866 | -0.11  |  0.964 |           |            |
| platelet_total     | seasonal_naive          | point    |           364 | 21.739 | 30.426 | -0.173 |  1.239 |           |            |
| platelet_total     | moving_average_7        | point    |           364 | 15.94  | 22.95  | -0.144 |  0.909 |           |            |
| platelet_total     | gradient_boosting       | point    |           364 | 15.043 | 20.686 | -2.646 |  0.857 |           |            |
| platelet_total     | moving_average_7_q      | q0.71    |           364 | 18.432 | 24.771 |  9.303 |  1.051 |     7.222 |      0.725 |
| platelet_total     | gradient_boosting_q     | q0.71    |           364 | 14.777 | 20.388 |  2.872 |  0.842 |     6.773 |      0.621 |
| platelet_total     | gradient_boosting_q_val | q0.80    |           364 | 16.088 | 21.435 |  6.952 |  0.917 |     5.958 |      0.681 |
| platelet_regular   | naive                   | point    |           364 | 16.604 | 23.581 | -0.11  |  0.953 |           |            |
| platelet_regular   | seasonal_naive          | point    |           364 | 21.286 | 30.109 | -0.154 |  1.222 |           |            |
| platelet_regular   | moving_average_7        | point    |           364 | 15.708 | 22.705 | -0.131 |  0.902 |           |            |
| platelet_regular   | gradient_boosting       | point    |           364 | 15.04  | 20.159 | -2.544 |  0.864 |           |            |
| platelet_regular   | moving_average_7_q      | q0.71    |           364 | 17.956 | 24.351 |  8.781 |  1.031 |     7.097 |      0.725 |
| platelet_regular   | gradient_boosting_q     | q0.71    |           364 | 14.5   | 20.083 |  2.667 |  0.833 |     6.679 |      0.621 |
| platelet_regular   | gradient_boosting_q_val | q0.80    |           364 | 16.364 | 21.369 |  7.515 |  0.94  |     5.927 |      0.695 |
| platelet_emergency | naive                   | point    |           364 |  1.495 |  2.209 |  0     |  1.293 |           |            |
| platelet_emergency | seasonal_naive          | point    |           364 |  1.525 |  2.227 | -0.019 |  1.319 |           |            |
| platelet_emergency | moving_average_7        | point    |           364 |  1.276 |  1.736 | -0.012 |  1.104 |           |            |
| platelet_emergency | gradient_boosting       | point    |           364 |  1.469 |  1.914 |  0.255 |  1.271 |           |            |
| platelet_emergency | moving_average_7_q      | q0.71    |           364 |  1.429 |  1.784 |  0.404 |  1.237 |     0.628 |      0.712 |
| platelet_emergency | gradient_boosting_q     | q0.71    |           364 |  1.46  |  1.84  |  0.359 |  1.264 |     0.653 |      0.679 |
| platelet_emergency | gradient_boosting_q_val | q0.80    |           364 |  1.638 |  1.987 |  0.807 |  1.418 |     0.577 |      0.766 |

## Chi phí đặt hàng theo dự báo tổng (công thức của bài báo gốc)

Xếp từ rẻ nhất đến đắt nhất.

| model                   | output   |   cost_total |   cost_per_day |   days_short_emergency |   days_short_any |   units_short |   units_excess |
|:------------------------|:---------|-------------:|---------------:|-----------------------:|-----------------:|--------------:|---------------:|
| gradient_boosting_q_val | q0.80    |   1.6681e+06 |        4582.69 |                      0 |              113 |          1659 |           4193 |
| gradient_boosting_q     | q0.71    |   1.7243e+06 |        4737.09 |                      0 |              135 |          2167 |           3204 |
| moving_average_7_q      | q0.71    |   1.8405e+06 |        5056.32 |                      0 |               99 |          1663 |           5045 |
| moving_average_7        | point    |   2.0429e+06 |        5612.36 |                      0 |              172 |          2935 |           2877 |
| gradient_boosting       | point    |   2.0616e+06 |        5663.74 |                      0 |              194 |          3218 |           2263 |
| naive                   | point    |   2.1606e+06 |        5935.71 |                      0 |              177 |          3098 |           3058 |
| seasonal_naive          | point    |   2.779e+06  |        7634.62 |                      0 |              172 |          3988 |           3925 |

## Độ nhạy theo phân vị đặt hàng — năm validation 2018-01-01 → 2018-12-31

Chỉ dùng dữ liệu trước tập test. Mục đích: kiểm tra critical ratio có gần phân vị rẻ nhất không.

|   quantile |   pinball |   coverage |   cost_total |   cost_per_day |   days_short_emergency |   days_short_any |   units_short |   units_excess |
|-----------:|----------:|-----------:|-------------:|---------------:|-----------------------:|-----------------:|--------------:|---------------:|
|       0.5  |     6.499 |      0.468 |   1.8202e+06 |        4986.85 |                      0 |              187 |          2906 |           1836 |
|       0.6  |     6.67  |      0.542 |   1.7192e+06 |        4710.14 |                      0 |              164 |          2510 |           2321 |
|       0.65 |     6.594 |      0.567 |   1.6689e+06 |        4572.33 |                      0 |              153 |          2277 |           2652 |
|       0.7  |     6.346 |      0.592 |   1.6103e+06 |        4411.78 |                      0 |              148 |          2061 |           2899 |
|       0.75 |     5.86  |      0.633 |   1.5378e+06 |        4213.15 |                      0 |              131 |          1742 |           3334 |
|       0.8  |     5.334 |      0.69  |   1.5019e+06 |        4114.79 |                      0 |              111 |          1479 |           3812 |
|       0.9  |     3.837 |      0.764 |   1.5542e+06 |        4258.08 |                      0 |               82 |           958 |           5376 |

## Kiểm tra dữ liệu

| name                                 | level   | passed   | detail                                                    |
|:-------------------------------------|:--------|:---------|:----------------------------------------------------------|
| schema                               | ERROR   | True     | đủ cột date, series, y                                    |
| series_present                       | ERROR   | True     | có đủ 3 chuỗi cần dự báo                                  |
| no_missing_values                    | ERROR   | True     | 0 giá trị rỗng                                            |
| non_negative                         | ERROR   | True     | 0 giá trị âm                                              |
| unique_series_date                   | ERROR   | True     | 0 dòng trùng (series, date)                               |
| continuous_dates[platelet_total]     | ERROR   | True     | 2016-01-01 → 2019-12-31, thiếu 1 ngày (cho phép tối đa 1) |
| continuous_dates[platelet_regular]   | ERROR   | True     | 2016-01-01 → 2019-12-31, thiếu 1 ngày (cho phép tối đa 1) |
| continuous_dates[platelet_emergency] | ERROR   | True     | 2016-01-01 → 2019-12-31, thiếu 1 ngày (cho phép tối đa 1) |
| zero_share[platelet_total]           | WARNING | True     | 0.0% số ngày bằng 0                                       |
| extreme_values[platelet_total]       | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                          |
| zero_share[platelet_regular]         | WARNING | True     | 0.0% số ngày bằng 0                                       |
| extreme_values[platelet_regular]     | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                          |
| zero_share[platelet_emergency]       | WARNING | False    | 55.9% số ngày bằng 0 (chuỗi thưa, MAPE không dùng được)   |
| extreme_values[platelet_emergency]   | WARNING | True     | 0 ngày lớn hơn 3 lần phân vị 99%                          |
| exog_no_missing                      | ERROR   | True     | 0 giá trị rỗng trong biến ngoại sinh                      |
