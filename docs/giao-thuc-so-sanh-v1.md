# Giao thức so sánh: bước 1 đến bước 3

**Khóa ngày 24/12/2026, trước khi chạy.** Thực hiện [đề xuất đã được giảng viên duyệt](meetings/2026-12-23-de-xuat-thi-nghiem.md). Giá trị cụ thể nằm trong [thesis_study.yaml](../configs/public/thesis_study.yaml). Nếu phải đổi quy tắc sau khi đã thấy kết quả, ghi thêm vào mục "Thay đổi" ở cuối, không sửa phần đã khóa.

Bước 4 (so ba chính sách trên năm 2019) sẽ có giao thức riêng, khóa trước khi chạy.

## Quy tắc chung

- **Dữ liệu:** tổng nhu cầu tiểu cầu hằng ngày, Zenodo 14651033. Ba bước này chỉ đọc đến 31/12/2018.
- **Cách chấm:** đi tiến từng ngày; mỗi dự báo chỉ dùng dữ liệu trước ngày đó. Mọi mô hình trong một bước được chấm trên cùng các ngày.
- **Chỉ số:** pinball trung bình của ba phân vị 0,1; 0,5; 0,9 quyết định, tính trước khi chỉnh khoảng mỗi đêm. MAE và bias (dự báo trừ thực tế) dùng để giải thích.
- **Có lợi:** khoảng tin cậy 95% của mức giảm pinball nằm hoàn toàn trên 0. Block bootstrap theo cặp, khối 14 ngày, 10.000 lần lấy mẫu. Khối 7 và 28 ngày chỉ để báo độ nhạy, không đổi quyết định.
- **Ghi lại:** mọi lần thử được lưu trong MLflow cùng dự báo từng ngày, phiên bản dữ liệu và commit, kể cả lần không thành công.

## Bước 1. Chọn biến cho từng mô hình (học 2016, chấm 2017)

1. Mọi mô hình bắt đầu từ cùng hai biến: nhu cầu hôm trước và tổng nhu cầu 7 ngày trước.
2. Mỗi vòng, thử thêm từng ứng viên còn lại. Trong các ứng viên **có lợi**, thêm ứng viên giảm pinball nhiều nhất.
3. Dừng khi không còn ứng viên nào có lợi.

Có 14 ứng viên: thứ trong tuần (bảy cột, thêm nguyên khối), nhu cầu trễ 2, 3, 7, 14, 28 ngày, trung bình 28 ngày, bốn biến ngày lễ và ba biến thời tiết của ngày hôm trước.

Sau bước 2, bộ biến đã chọn được so với hai biến ban đầu trên năm 2018. Phép so này chỉ để biết lựa chọn có còn đúng ở năm khác hay không; nó không đổi bộ biến.

## Bước 2. Dò thông số và chấm mọi mô hình (dò trên 2017, chấm trên 2018)

1. Mỗi mô hình có đúng 12 cấu hình. Chọn cấu hình có pinball thấp nhất năm 2017.
2. Chấm cả bảy mô hình và trung bình 7 ngày trên năm 2018, huấn luyện lại mỗi 30 ngày.
3. Mô hình khởi đầu chung của ba chính sách là mô hình có pinball thấp nhất năm 2018. Không mô hình nào bị loại khỏi danh sách.

Nếu khoảng tin cậy giữa mô hình đứng đầu và các mô hình khác chứa 0 thì phải nói rõ là chưa phân biệt được, dù vẫn dùng mô hình đứng đầu.

## Bước 3. Chọn nhịp huấn luyện lại (2018)

1. Chạy mô hình khởi đầu với nhịp 1, 3, 7, 30, 90 ngày và không huấn luyện lại.
2. Tìm nhịp có pinball thấp nhất trong năm nhịp có huấn luyện lại.
3. Chọn nhịp **thưa nhất** mà không kém rõ ràng so với nhịp đó, tức khoảng tin cậy của mức kém hơn vẫn chứa 0.

Không huấn luyện lại được báo kèm. Nếu nhịp được chọn không có lợi so với không huấn luyện lại thì ghi đúng như vậy. Các mô hình còn lại cũng được chạy với mọi nhịp để tham khảo, không dùng để chọn.

## Điều cần nói rõ khi báo cáo

- Nhóm đã xem kết quả năm 2018 và 2019 trong các nghiên cứu trước, nên đây không phải kiểm tra trên dữ liệu chưa từng thấy.
- Bước 1 chỉ học từ một năm, nên mỗi dịp lễ mới xuất hiện một lần trước khi được dự báo.
- Thử nhiều ứng viên thì có thể có ứng viên thắng do may mắn. Phép so trên năm 2018 ở bước 1 nhằm phát hiện điều này.

## Thay đổi

**24/12/2026, sau khi đã thấy kết quả bước 1 và bước 2.** Không quy tắc hay quyết định nào thay đổi. Phần này ghi những điều phần khóa chưa nói rõ và hai phép kiểm tra thêm.

- **Cách tạo khoảng không giống nhau giữa các mô hình.** Ridge, Lasso, ElasticNet và trung bình 7 ngày lấy khoảng từ sai số của **365 ngày gần nhất** (`lookback_days: 365` trong tệp thông số). Hồi quy phân vị và ba mô hình cây học khoảng từ toàn bộ lịch sử.
- **Kiểm tra thêm 1:** chấm lại năm 2018 khi các mô hình dùng 365 ngày chuyển sang dùng toàn bộ lịch sử.
- **Kiểm tra thêm 2:** thử lại 14 ứng viên của bước 1 trên năm 2017 với thông số đã dò, vì bước 1 chọn biến trước khi dò thông số.
- Hai phép kiểm tra này được nghĩ ra sau khi xem kết quả, nên chỉ dùng để giải thích. Kết quả nằm trong MLflow, thí nghiệm `thesis-checks`.
- **Bộ biến trên năm 2018:** bước 1 không thêm biến nào, nên bộ biến đã chọn trùng với hai biến ban đầu và phép so trên năm 2018 không có gì để so.
- **Lệnh chạy:** dòng ghi chú `--stage all` trong tệp thông số không dùng được. Chạy từng bước, ví dụ `--stage predictors`. Tệp thông số được giữ nguyên để mã băm của nó khớp với các lần chạy đã lưu.
