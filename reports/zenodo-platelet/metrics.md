# Kết quả backtest — zenodo-platelet

> File này được pipeline sinh tự động, không sửa tay.

- Nguồn dữ liệu: `zenodo_platelet` (sha256 `31bb59b343dd…`)
- Code: commit `191b9e4-dirty` · cấu hình `configs/zenodo.yaml`
- MLflow run: `e477573b725b45fdb9333f5c13fce89c`
- Test từ 2019-01-01, train lại mỗi 30 ngày

- Dựng lại ngày 2016-01-01 → 2019-12-31 (1460 dòng), khớp 100% với cột thứ (đã sửa tên lệch), tháng, năm trong file.
- Ngày không có trong file: ['2019-03-01'].

## Độ chính xác (dự báo 1 ngày tới)

| series             | model             |   n_test_days |    mae |   rmse |   bias |   mase |
|:-------------------|:------------------|--------------:|-------:|-------:|-------:|-------:|
| platelet_total     | naive             |           364 | 16.912 | 23.866 | -0.11  |  0.964 |
| platelet_total     | seasonal_naive    |           364 | 21.739 | 30.426 | -0.173 |  1.239 |
| platelet_total     | moving_average_7  |           364 | 15.94  | 22.95  | -0.144 |  0.909 |
| platelet_total     | gradient_boosting |           364 | 15.388 | 21.222 | -2.174 |  0.877 |
| platelet_regular   | naive             |           364 | 16.604 | 23.581 | -0.11  |  0.953 |
| platelet_regular   | seasonal_naive    |           364 | 21.286 | 30.109 | -0.154 |  1.222 |
| platelet_regular   | moving_average_7  |           364 | 15.708 | 22.705 | -0.131 |  0.902 |
| platelet_regular   | gradient_boosting |           364 | 15.021 | 20.573 | -2.886 |  0.863 |
| platelet_emergency | naive             |           364 |  1.495 |  2.209 |  0     |  1.293 |
| platelet_emergency | seasonal_naive    |           364 |  1.525 |  2.227 | -0.019 |  1.319 |
| platelet_emergency | moving_average_7  |           364 |  1.276 |  1.736 | -0.012 |  1.104 |
| platelet_emergency | gradient_boosting |           364 |  1.508 |  1.917 |  0.372 |  1.305 |

## Chi phí đặt hàng theo dự báo tổng (công thức của bài báo gốc)

| model             |   cost_total |   cost_per_day |   days_short_emergency |   days_short_any |   units_short |   units_excess |
|:------------------|-------------:|---------------:|-----------------------:|-----------------:|--------------:|---------------:|
| naive             |   2.1606e+06 |        5935.71 |                      0 |              177 |          3098 |           3058 |
| seasonal_naive    |   2.779e+06  |        7634.62 |                      0 |              172 |          3988 |           3925 |
| moving_average_7  |   2.0429e+06 |        5612.36 |                      0 |              172 |          2935 |           2877 |
| gradient_boosting |   2.0797e+06 |        5713.46 |                      0 |              180 |          3197 |           2406 |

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
