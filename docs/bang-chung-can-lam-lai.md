# Bằng chứng cũ cần làm lại

Lập ngày 23/12/2026, trước khi làm lại mục nào.

**Cập nhật 27/12/2026.** Đã có [giao thức mới](giao-thuc-2019-v2.md) và đã chạy lại cả 2018 lẫn 2019: xem [báo cáo tiến độ 24/12 – 26/12](meetings/2026-12-26-bao-cao-tien-do.md). Trong báo cáo khóa luận, các bảng 2018 đã sinh lại ngày 25/12; các tệp `report/generated/2019-*` vẫn từ lần chạy cũ. Slide và kịch bản chưa được rà lại theo danh sách này.

Mọi kết quả có trước nhánh `fix/daily-data-feed`, kể cả lần chạy 2019 đã niêm phong, được coi là **bản nháp**. Lý do chính: các lần chạy đó đọc một tệp dữ liệu đầy đủ, không đổi, còn hệ thống nay nhận dữ liệu từng ngày, lưu phiên bản mỗi đêm và chấm cả ngày đến trễ. Số liệu mới có thể giống hoặc khác số cũ; không được giả định trước.

Không xóa hay ghi đè bản cũ. Tag `prod2019-protocol-v1`, `prod2019-results-v1` và gói `data/exports/production-2019-46280f9/` được giữ làm lưu trữ.

## Thứ tự làm lại

1. Chốt giao thức mới (mục A) **trước khi** chạy.
2. Chạy lại nghiên cứu 2018 (mục B), rồi diễn tập 2018 và năm được chọn (mục C), từ commit sạch, chế độ phát triển tắt, kho trống.
3. Sinh lại bảng và hình (mục D).
4. Sửa các câu kết luận (mục E), rồi mới cập nhật trang công khai (mục F).

## A. Giao thức và hồ sơ của lần chạy cũ

| Tệp | Phần dựa vào bằng chứng cũ | Việc cần làm |
|---|---|---|
| `docs/giao-thuc-2019.md` | Toàn bộ: cấu hình, mã băm dữ liệu, căn cứ chọn thông số từ 2018, quy tắc chạy một lần | Viết giao thức mới, giữ tệp này làm lưu trữ |
| `docs/luu-tru/nhat-ky-2019.md` | Toàn bộ: 365 đêm, 19 trên 19 phép kiểm tra, giờ chạy, tái lập | Mở nhật ký mới cho lần chạy mới |
| `docs/tai-lap.md` | Lệnh trỏ vào gói 2019; mục "Kết quả tái lập từ gói" | Làm lại trên gói mới, thêm bước khôi phục từng đêm |
| `docs/luu-tru/kiem-tra-man-hinh.md` | Mọi giá trị đã đối chiếu trên trang Prod 2019 và Dev 2018 | Kiểm tra lại từng ô |

## B. Nghiên cứu trên năm 2018

Các nghiên cứu này phát lại cả tệp bằng cấu hình Dev, đường tính đó không đổi trong nhánh này. Chúng vẫn nằm trong danh sách vì toàn bộ bằng chứng cũ là bản nháp và vì thông số Production được chọn từ đây.

| Tệp kết quả | Nội dung | Nơi trích dẫn |
|---|---|---|
| `reports/zenodo_selection.csv`, `zenodo_shortlists.csv`, `zenodo_enrichment.csv`, `zenodo_conditional.csv` | Chọn biến và mô hình | Báo cáo, mục Chọn mô hình; `docs/nghien-cuu.md` |
| `reports/zenodo_reference_2018.csv` | Mức tham chiếu 2018 | Ngưỡng cảnh báo |
| `reports/zenodo_policy_comparison.csv` | Fixed, Scheduled, Adaptive | Báo cáo, mục So sánh chính sách; `docs/giao-thuc-2019.md`, mục 2; `docs/nghien-cuu.md` |
| `reports/zenodo_imputation_sensitivity.csv` | Ảnh hưởng của cách điền ngày thiếu | `docs/nghien-cuu.md` |
| `reports/zenodo_extra_2018/`, `reports/zenodo_change_points/` | Bốn phân tích bổ sung | `docs/phan-tich-bo-sung-2018.md`; báo cáo, mục Phân tích bổ sung |
| `reports/zenodo_change_points_2019/` | Điểm thay đổi có dữ liệu 2019 | Chưa thấy tài liệu nào trích trực tiếp |

Các bảng kê đi kèm cần cập nhật mã lượt chạy: `docs/luu-tru/mlflow-study-inventory.md`, `docs/mlflow-plan.md`, `docs/nghien-cuu.md`.

## C. Lịch sử vận hành

| Bằng chứng cũ | Phụ thuộc |
|---|---|
| Lần chạy Production 2019 và gói `production-2019-46280f9` (dự báo, giám sát, cảnh báo, gate, shadow, bảy phiên bản mô hình, `evaluation/*.csv`) | Mọi con số 2019 |
| Diễn tập 2018 `staging/rehearsal-2018-46280f9` | Báo cáo, mục Diễn tập năm 2018 |
| So sánh lượt 2019 cũ và mới (`tools/compare_2019_runs.py`) | Báo cáo, mục So với kết quả 2019 đã xem trước đó |

Lần thử 30 đêm của nhánh này **không phải bằng chứng**: chạy ở chế độ phát triển và mang nhãn `development, not evidence`.

## D. Bảng, biểu đồ và ảnh chụp

| Tệp | Sinh từ |
|---|---|
| `report/generated/2018-*.tex`, `2018-28-ngay.pdf` | Diễn tập 2018 |
| `report/generated/2019-*.tex`, `2019-28-ngay.pdf` | Gói 2019 |
| `report/generated/so-lieu.tex`, `cuoi-nam.tex` | Cả hai; `so-lieu.tex` chứa các con số được gọi trong lời văn |
| `docs/figures/2026-12-20-fig-model-selection.png`, `2026-12-23-fig-*.png` | Nghiên cứu 2018, gói 2019 |
| `report/figures/*.png` | Ảnh chụp giao diện với dữ liệu cũ |
| `report/bao-cao.pdf`, `slides.pdf`, `kich-ban.pdf` | Biên dịch lại sau cùng |

`report/slides.tex` và `report/kich-ban.tex` lấy một phần số từ `report/generated/so-lieu.tex`, nhưng cũng có số gõ tay (ví dụ tọa độ biểu đồ so sánh mô hình trong slide, câu "4,4 phần trăm trên cùng 363 ngày" trong kịch bản). Số gõ tay và lời diễn giải phải sửa từng chỗ.

## E. Các kết luận dựa vào bằng chứng cũ

| Kết luận | Ở đâu |
|---|---|
| Ridge là mô hình khởi đầu phù hợp hơn gradient boosting trên 2018 | Báo cáo, chương 2018; báo cáo tiến độ, 3.2; README |
| Gradient boosting cũ có kết quả tốt hơn Ridge trên 2019 | Báo cáo, mục So với kết quả 2019 đã xem; báo cáo tiến độ, 3.5 |
| Pinball, MAE và độ phủ của Fixed, Scheduled, Adaptive; chưa chứng minh được Adaptive tốt hơn | Tóm tắt, Abstract, hai chương kết quả, Kết luận, slide, kịch bản; báo cáo tiến độ, 3.3 và 3.5 |
| Độ phủ thấp hơn mức 80% và sai số tăng vào tháng 12 | Báo cáo, hai chương kết quả; báo cáo tiến độ, 3.6 |
| Số cảnh báo, số lần gate, promote, reject và ứng viên đang chờ | Báo cáo, mục Cảnh báo và quyết định mô hình; báo cáo tiến độ, 3.5 và Phụ lục B |
| Pinball, MAE và bias 2018, 2019 của bốn phương án; độ phủ và số ngày vượt khoảng năm 2019; so sánh cách đổi loại mô hình trên 2018 | `docs/meetings/2026-12-23-de-xuat-thi-nghiem.md`, cả ba câu hỏi |
| 365 trên 365 đêm thành công; đạt 19 trên 19 phép; tái lập được trên ARM và x86-64 | Tóm tắt, mục Kiểm chứng và gói bằng chứng, Kết luận; `docs/luu-tru/nhat-ky-2019.md` |
| "Chạy đúng một lần, không chỉnh theo kết quả 2019" | README, `docs/van-hanh.md` (mục Về năm 2019), báo cáo, mục Tính chất của lần chạy |
| Mô tả hệ thống chưa có dữ liệu lớn dần, phiên bản mỗi đêm và cách chấm ngày trễ | Báo cáo, mục Vòng lặp hằng đêm, Giám sát, Tái lập, Hạn chế; `docs/kien-truc.md` |
| Dự báo 31/12/2019 (85,9; khoảng 56,9–120,3) dùng để trình diễn | Báo cáo tiến độ, phần Minh họa; kịch bản |

Câu "chạy đúng một lần" cần được viết lại trung thực: năm 2019 đã được xem nhiều lần, nên lần chạy mới cũng không phải là kiểm tra trên dữ liệu chưa từng thấy.

## F. Nơi đang hiển thị số cũ

Trang công khai (dự báo, Grafana, MLflow, Prefect) là bản sao của lần chạy 2019 cũ. Giữ nguyên cho đến khi có bằng chứng mới và có người duyệt việc thay.

## Không cần làm lại

- Trích dẫn và cơ sở lý thuyết (`report/kiem-tra-trich-dan.md`, `docs/co-so-ly-thuyet.md`).
- Sơ đồ kiến trúc, trừ khi thêm bước phiên bản dữ liệu vào hình.
- Tài liệu và dữ liệu thời tiết không có trong mô hình.
