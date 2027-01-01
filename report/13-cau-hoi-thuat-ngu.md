# BloodCast · Thuật ngữ dùng trong 13 slide và lời dẫn

**KEEP** giữ nguyên thuật ngữ. **CANONICAL** dùng cách gọi tiếng Việt trong bảng. **KEEP+NOTE** giữ thuật ngữ trên slide và giải thích ngắn trong lời dẫn khi xuất hiện lần đầu.

## Machine Learning và MLOps

| Source Term | Action | Final Slide Term |
|---|---|---|
| Machine Learning | KEEP | ML |
| MLOps | KEEP | MLOps |
| Pipeline | KEEP | Pipeline |
| Training | CANONICAL | Huấn luyện |
| Retraining | CANONICAL | Huấn luyện lại |
| Fine-tuning | KEEP | Fine-tuning |
| Feature | CANONICAL | Đặc trưng |
| Feature engineering | KEEP | Feature engineering |
| Feature drift | KEEP+NOTE | Feature drift |
| Feature sensitivity | CANONICAL | Độ nhạy theo đặc trưng |
| Hyperparameter | CANONICAL | Siêu tham số |
| Model weights | CANONICAL | Trọng số mô hình |
| Training dataset | CANONICAL | Tập huấn luyện |
| Ground truth | CANONICAL | Giá trị thực tế |
| Actuals | CANONICAL | Dữ liệu thực tế |
| Observed days | CANONICAL | Ngày có dữ liệu thực tế |
| Rolling window | KEEP+NOTE | Rolling window |
| Expanding window | KEEP+NOTE | Expanding window |
| Shadow deployment | KEEP+NOTE | Shadow deployment |
| Champion | KEEP | Champion |
| Challenger | KEEP | Challenger |
| Experiment / Trial | CANONICAL | Thử nghiệm |
| MLflow Experiment | KEEP | Experiment |
| Model rollback | KEEP | Rollback |
| Random Forest | KEEP | Random Forest |
| Gradient Boosting | KEEP | Gradient Boosting |
| LSTM | KEEP | LSTM |

## Đánh giá mô hình và dự báo

| Source Term | Action | Final Slide Term |
|---|---|---|
| Baseline model | KEEP | Baseline |
| 90-day moving average | CANONICAL | Trung bình trượt 90 ngày |
| Residual | CANONICAL | Phần dư |
| Residual forecasting | CANONICAL | Dự báo phần dư |
| Prediction interval | CANONICAL | Khoảng dự báo |
| Interval calibration | CANONICAL | Hiệu chỉnh khoảng dự báo |
| Coverage | CANONICAL | Độ phủ |
| Confidence interval | CANONICAL | Khoảng tin cậy |
| Pinball loss | KEEP+NOTE | Pinball loss |
| Mean Absolute Error | KEEP | MAE |
| Kolmogorov–Smirnov statistic | CANONICAL | Thống kê KS |
| Forecast horizon | CANONICAL | Tầm dự báo |
| Backtesting | KEEP+NOTE | Backtesting |
| Holm correction | CANONICAL | Hiệu chỉnh Holm |

Ở slide 7, ghi cụ thể 7 ngày và 30 ngày theo giao diện. Ở slide 11, giải thích trong lời dẫn rằng phần dư là phần chênh lệch so với baseline. Baseline trong phép tính này là trung bình trượt 90 ngày.

## Hạ tầng và triển khai

| Source Term | Action | Final Slide Term |
|---|---|---|
| Infrastructure | CANONICAL | Hạ tầng |
| Scalability | CANONICAL | Khả năng mở rộng |
| CI/CD | KEEP | CI/CD |
| Container image | KEEP | Container image |
| Deployment | CANONICAL | Triển khai |
| Latency | KEEP | Latency |
| P95 latency | KEEP+NOTE | P95 latency |
| Throughput | KEEP+NOTE | Throughput |
| Load testing | CANONICAL | Kiểm thử tải |
| Concurrent requests | CANONICAL | Request đồng thời |
| Monitoring | CANONICAL | Giám sát |
| Data validation | KEEP | Data validation |
| AWS, ECS, EC2, Fargate, RDS, S3 | KEEP | AWS, ECS, EC2, Fargate, RDS, S3 |
| PostgreSQL, SQLite, MLflow, Grafana | KEEP | PostgreSQL, SQLite, MLflow, Grafana |

## Nghiệp vụ

| Source Term | Action | Final Slide Term |
|---|---|---|
| Platelets | CANONICAL | Tiểu cầu |
| Red blood cells | CANONICAL | Hồng cầu |
| Blood demand forecasting | CANONICAL | Dự báo nhu cầu máu |
| Inventory | CANONICAL | Tồn kho |
| Hypothetical supply | CANONICAL | Nguồn cung giả định |
| Donor recruitment | CANONICAL | Vận động hiến máu |
