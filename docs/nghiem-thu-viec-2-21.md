# Nghiệm thu Việc 2 đến Việc 21

Lập ngày 23/12/2026. Tiêu chí lấy từ `plan.md` (tệp làm việc, không nằm trong Git). Bằng chứng là test, commit và tệp đọc lại được.

Hai gói bằng chứng: 2018 là `data/exports/staging/rehearsal-2018-46280f9`, 2019 là `data/exports/production-2019-46280f9`. Commit phát hành là `46280f9`. Mọi test nêu dưới đây nằm trong bộ 622 phép đã đạt trên commit đó, trừ khi ghi khác.

## Ngoại lệ

| Việc | Phần chưa làm | Lý do |
|---|---|---|
| 14, bước 4 | Giấy phép và `CITATION.cff` | Tạm hoãn theo Q7 |
| 15, bước 3–5 | Workflow GitHub | Cần đẩy mã (Q6). Đã thay bằng việc chạy trên máy x86_64 khác, đúng như kế hoạch cho phép |
| 18, bước 3 | Gửi mã băm cho giảng viên | Người dùng tự gửi. Chưa có mốc thời gian độc lập trước đêm đầu tiên |
| 20, bước 5 | Người ngoài nhóm tái lập từ gói | Cần người khác |

Hai lượt lỗi của bản staging **cũ** (22/12/2026, 11:44:22 và 12:44:21 UTC) không rõ nguyên nhân: container đã bị xóa và nhật ký Docker của giờ đó không còn. Việc 16 bước 3 cho phép giữ nhãn `[CHƯA KIỂM CHỨNG]` khi giờ không đối chiếu được. Hai lượt này thuộc bản gradient boosting đã thay, không nằm trong nghiên cứu 2018, diễn tập hay gói nào mà khóa luận dùng.

## Từng việc

| Việc | Tiêu chí | Bằng chứng |
|---|---|---|
| 2 | Thiếu điểm quyết định, NaN hay vô cực thì FAIL | `70db395`; `test_a_missing_decision_score_fails` (12 ca), `test_only_the_first_promotion_may_lack_scores` |
| 3 | Mỗi đêm đúng một lần thành công; phiên bản bị bỏ dở được giải thích | `72627b2`, `bf07624`, `f8d4ccf`; `test_duplicate_nights_fail_but_retries_pass`, `test_a_version_left_by_a_failed_night_is_accounted_for`. Diễn tập 2018 bị ngắt một lần và phục hồi: 365 `ok`, 1 `interrupted` |
| 4 | Khoảng thời gian lấy từ cấu hình | `2a9f239`; `test_a_history_that_starts_late_fails`, `test_a_history_that_runs_past_the_configured_end_fails` |
| 5 | Mỗi dòng biết được tạo lúc nào, bởi bản nào | `1e22b6e`; `test_each_forecast_says_when_and_by_what_it_was_issued`, `test_verifier_checks_who_issued_each_forecast` (5 ca). Trong hai gói, không dòng nào trống `issued_at`, `git_head`, `config_sha256`, `flow_run_id`, `recorded_at` |
| 6 | Lưu đầu vào, giá trị điền và thời gian từng bước; phép kiểm tra 19 | `b8055c1`; `test_a_night_keeps_its_inputs`, `test_an_imputed_day_is_marked`, `test_verifier_compares_night_details_with_the_raw_source` (6 ca). Hai gói đều có 365 dòng; năm 2019 có một ngày điền (01/03) |
| 7 | Mọi dự báo có dấu vết đọc lại được và không bị xóa | `005f7dc`, `69a8c5f`; `test_every_forecast_has_a_trace_that_can_be_read_back`, `test_kept_traces_are_never_deleted`. Gói 2018: 435 trên 435; gói 2019: 447 trên 447 |
| 8 | Điểm lưu đủ chữ số; hồ sơ MLflow đầy đủ | `9a4a7c6`, `48bf32e`; `test_decision_scores_are_stored_unrounded`, `test_one_mlflow_run_must_match_every_score_of_a_decision`, `test_shadow_decision_keeps_the_days_it_was_taken_on`. `score_precision` là `full` ở cả hai gói |
| 9 | Ghi đủ môi trường, đúng image | `b98a741`; `test_environment_snapshot_is_complete_stable_and_holds_no_secret`, `test_up_refuses_an_image_that_is_not_this_release`. `environment.json` có trong hai gói; image gốc ghim theo digest |
| 10 | Sao lưu chỉ khôi phục thứ đang chạy; lịch dừng sau khi đồng bộ; giữ log | `ae936d6`, `8cfbe40`, `30fbf42`; `test_backup_leaves_a_stopped_scheduler_stopped`, `test_the_schedule_stops_once_the_last_night_is_in_mlflow`, `test_logs_are_saved_before_containers_are_replaced`. Phép thử luật Prometheus chạy lại ngày 23/12: đạt |
| 11 | So sánh chính sách trên cùng ngày, không đụng Production | `4c6e400`; `test_every_policy_is_scored_on_the_planned_days`, `test_only_the_verified_export_is_accepted`, `test_production_registry_is_untouched`. Năm 2019: 364 ngày mỗi chính sách, giám sát 363 ngày |
| 12 | Đo ảnh hưởng của quy tắc điền trên 2018 | `e819e88`; `reports/zenodo_imputation_sensitivity.csv`. Giữ quy tắc theo P8 |
| 12b | Ridge là mô hình khởi đầu, bỏ thời tiết, chạy lại nghiên cứu 2018 | `c60174e`, `db74250`, `d10cc35`; `test_every_public_run_starts_from_the_approved_ridge_without_weather`, `test_ridge_runs_are_reproduced_from_mlflow_alone`. Xem bảng nghiên cứu bên dưới |
| 12c | Bốn phân tích của báo cáo 20/12, chốt phương pháp trước | Phương pháp `f75413f`, kết quả 2018 `4e40953`, đều trước đêm 2019 đầu tiên. PELT cho 2019 chạy sau khi niêm phong (`99e26ce`) với tham số đã chốt, đúng như phương pháp đã ghi |
| 13 | Gói tự đủ, có mã băm, không có bí mật | `f868ae2`, `393dede`, `46280f9`; `test_a_moved_bundle_still_reproduces`, `test_checksums_cover_every_file`, `test_a_clone_of_the_sealed_source_verifies`, `test_a_setting_value_in_a_file_is_reported_without_showing_it`; `tests/test_readiness.py` (13 ca). Gói chứa một commit thay cho toàn bộ lịch sử |
| 14 | Giao thức và hướng dẫn tái lập | `fa953f6`, `0028428`; `docs/giao-thuc-2019.md`, `docs/tai-lap.md`. Mọi script nêu trong `docs/nghien-cuu.md` còn tồn tại và chạy được `--help` (11 trên 11) |
| 15 | Dựng lại năm 2018 trên máy khác kiến trúc | `1cb54a5`, `12060d6`, `fab246e`. Hai máy x86_64: lệch lớn nhất 8,5e-14, 0 quyết định khác |
| 16 | Diễn tập 2018 trên commit cuối | 622 test đạt; 365 trên 365 đêm; `COMPLETE` 19 trên 19; khôi phục thử đạt; tái lập chỉ từ gói đạt |
| 17 | Sao lưu, khôi phục thử, rồi mới dọn kho cũ | Bản sao lưu kiểm tra đạt, khôi phục thử 596 tệp không lỗi, dọn đúng một lần. `.env.demo` được chép với quyền 600 |
| 18 | Đóng băng đúng commit đã diễn tập | Tag `prod2019-protocol-v1` trỏ `46280f9`, ghi mã băm cấu hình, dữ liệu và hai image. Test từ bản mã nguồn một commit: 621 đạt, 1 bỏ qua vì cần commit cũ hơn |
| 19 | Chạy 2019 đúng một lần | Kiểm tra trước khi chạy đạt 17 trên 17. 365 trên 365 đêm, 0 lỗi, 0 lần ngắt ([nhật ký](nhat-ky-2019.md)) |
| 20 | Kiểm chứng, niêm phong, sao lưu | `COMPLETE` 19 trên 19, một bản phát hành, một image. Bản sao ở `home-pc` khớp mã băm. Tag `prod2019-results-v1` |
| 21 | Khóa luận lấy số từ gói | `tools/report_tables.py` sinh lại mọi bảng và biểu đồ trùng từng byte với `report/generated/`. Ba tài liệu biên dịch không lỗi. Trích dẫn: [kiem-tra-trich-dan.md](../report/kiem-tra-trich-dan.md), 44 nguồn đã mở. Từng ô giao diện: [kiem-tra-man-hinh.md](kiem-tra-man-hinh.md) |

Bốn test trong kế hoạch được viết với tên khác, cùng nội dung: `test_an_incomplete_history_is_not_ready` thành `test_what_is_missing_is_named`; `test_release_gate_accepts_a_store_with_the_old_key` thành `test_release_gate_reads_a_store_with_the_old_name_of_the_configuration_hash`; `test_verifier_catches_an_altered_feature` thành `test_verifier_compares_night_details_with_the_raw_source`; `test_the_bundle_holds_no_setting_values` thành `test_a_setting_value_in_a_file_is_reported_without_showing_it`.

## Nghiên cứu 2018 đã chạy lại với Ridge

Đọc từ MLflow bàn làm việc ngày 23/12/2026. Mọi bản ghi kết quả đều `FINISHED`.

| Nghiên cứu | Thí nghiệm | Số bản ghi |
|---|---|---|
| Backtest | `zenodo-2018-backtest` | 49 |
| Sàng lọc biến, bổ sung biến, chọn mô hình | `zenodo-2018-screening`, `-enrichment`, `-selection` | 401, 8, 9 |
| Chính sách | `zenodo-2018-policies`, `-versions` | 5, 25 |
| Lịch huấn luyện lại | `zenodo-2018-retrain-schedule` | 4 |
| Hiệu chỉnh | `zenodo-2018-calibration` | 26 |
| Ngưỡng cảnh báo và cách đặt ngưỡng | `zenodo-2018-alert-thresholds`, `-threshold-variants` | 3, 4 |
| Nhìn lại quyết định | `zenodo-2018-decision-hindsight` | 5 |
| Bốn phân tích thêm | `zenodo-change-points`, `zenodo-2018-refit-frequency`, `-median-correction`, `-size-aware-alert` | 2, 3, 4, 4 |

Sổ `development-studies-ledger` có 12 lượt gọi: 8 xong, 2 lỗi và 2 bị dừng. Các lượt lỗi và bị dừng thuộc `selection` (3) và `recovered` (1). Cả hai đã được chạy lại đến khi xong, với cùng mã băm mã nguồn.
