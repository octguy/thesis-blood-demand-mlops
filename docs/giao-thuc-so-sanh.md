# Giao thức so sánh (v2): bước 1 đến bước 3

**Khóa ngày 24/12/2026, trước khi chạy bản v2.** Thực hiện [đề xuất đã được giảng viên duyệt](meetings/2026-12-23-de-xuat-thi-nghiem.md). Giá trị cụ thể nằm trong [thesis_study.yaml](../configs/public/thesis_study.yaml). Bản v1 và toàn bộ kết quả cũ được giữ nguyên để đối chiếu ([giao-thuc-so-sanh-v1.md](giao-thuc-so-sanh-v1.md), [thesis_study_v1.yaml](../configs/public/thesis_study_v1.yaml), `reports/thesis_study_v1/`, MLflow `thesis-1-predictors`, `thesis-2-models`, `thesis-checks`). Nếu phải đổi quy tắc sau khi đã thấy kết quả v2, ghi thêm vào mục "Thay đổi" ở cuối, không sửa phần đã khóa.

Bước 4 (so ba chính sách trên năm 2019) sẽ có giao thức riêng, khóa trước khi chạy.

## Lý do làm bản v2 từ kết quả bản v1

Bản v1 phát hiện bốn điểm yếu của nền tảng mô hình cần sửa trước bước 3 và bước 4:

1. **Bất đối xứng về độ dài lịch sử khoảng dự báo:** ở v1, Ridge, Lasso, ElasticNet và trung bình 7 ngày tính khoảng từ 365 sai số gần nhất (`lookback_days: 365`), còn hồi quy phân vị và ba mô hình cây học khoảng từ toàn bộ lịch sử. Trên chuỗi có xu hướng tăng, riêng cửa sổ 365 ngày tạo lợi thế 1,5–1,9% pinball cho nhóm tuyến tính (phần lớn chênh lệch giữa Ridge và hồi quy phân vị).
2. **Dự báo mức thô không xử lý xu hướng tăng:** nhu cầu trung bình tăng qua từng năm (`58,7 → 66,1 → 72,1` từ 2016 đến 2018). Khi dự báo trực tiếp mức `y`, mô hình cây bị trần dự báo ở mức đã thấy khi huấn luyện, còn hồi quy tuyến tính có điều chuẩn bị kéo về trung bình quá khứ.
3. **Cổng chọn biến quá thiếu lực ở bước 1:** đòi hỏi khoảng tin cậy 95% trên một năm (365 ngày) nằm hoàn toàn trên 0 cho từng biến lẻ trong 14 biến có nửa độ rộng trung vị 0,8–1,7% pinball, nên không giữ được biến lịch nào (kể cả thứ trong tuần và ngày lễ) và khiến cả 7 mô hình rút về cùng hai biến, trong đó ba mô hình tuyến tính tương quan ~0,999.
4. **Lưới dò cây bị chạm biên dưới:** ba mô hình cây dùng `min_samples_leaf=5`, `learning_rate` đến 0,1 và đến 15 lá, nên cả ba chạm góc dưới của lưới (3 lá, 0,03; 100 cây cho LightGBM và HistGBDT).

## Quy tắc chung (v2)

- **Dữ liệu:** tổng nhu cầu tiểu cầu hằng ngày, Zenodo 14651033. Ba bước này chỉ đọc đến 31/12/2018. Dữ liệu học bắt đầu từ 30/01/2016 (bỏ 29 ngày đầu để đủ lịch sử cho cửa sổ 28 ngày; Tết 2016 từ 07–13/02/2016 vẫn nằm trọn trong tập học).
- **Cùng mức nền nhân quả (`target_anchor: level_90`):** mọi mô hình đều dự báo độ lệch $d_t = y_t - \text{level\_90}_t$ với $\text{level\_90}_t$ là trung bình trượt 90 ngày trước ngày $t$ (`min_periods=28`, chỉ dùng $y_{t-1}$ trở về trước), rồi cộng lại $\hat{y}_{t,q} = \max(0, \text{level\_90}_t + \hat{d}_{t,q})$. Nhờ tính bất biến dịch chuyển của hàm pinball, tối ưu pinball trên $d_t$ tương đương tối ưu trên $y_t$, đồng thời cả mô hình tuyến tính lẫn mô hình cây đều ngoại suy được mức xu hướng mới. Mọi biến trễ và trung bình trượt đầu vào cũng tính theo độ lệch so với `level_90`.
- **Cùng toàn bộ lịch sử học:** không mô hình nào có cửa sổ 365 ngày riêng; cả bảy mô hình và mốc trung bình 7 ngày (`lookback_days: null`) đều học từ toàn bộ lịch sử trước ngày dự báo, huấn luyện lại mỗi 30 ngày trong bước 1 và 2.
- **Cách chấm:** đi tiến từng ngày; mỗi dự báo chỉ dùng dữ liệu trước ngày đó. Mọi mô hình trong một bước được chấm trên cùng các ngày.
- **Chỉ số:** pinball trung bình của ba phân vị 0,1; 0,5; 0,9 quyết định, tính trước khi chỉnh khoảng mỗi đêm. MAE và bias (dự báo trừ thực tế) dùng để giải thích.
- **Có lợi (cho suy luận thống kê):** khoảng tin cậy 95% của mức giảm pinball nằm hoàn toàn trên 0. Block bootstrap theo cặp, khối 14 ngày, 10.000 lần lấy mẫu. Khối 7 và 28 ngày báo kèm để kiểm tra độ nhạy, không đổi quyết định.
- **Ghi lại:** mọi lần thử được lưu trong MLflow (`thesis-v2-1-predictors`, `thesis-v2-2-models`) cùng dự báo từng ngày, phiên bản dữ liệu DVC và commit, kể cả lần không được chọn.

## Bước 1. Chọn nhóm biến cho từng mô hình (chọn trên 2017)

1. Mọi mô hình bắt đầu từ cùng hai biến độ lệch: `dev_lag_1` ($y_{t-1} - \text{level\_90}_t$) và `dev_roll_mean_7` ($\text{roll\_mean\_7}_t - \text{level\_90}_t$), với thông số điều chuẩn vừa phải ở giữa lưới dò.
2. Thay vì thử rời 14 cột lẻ, các ứng viên được gom thành **6 nhóm miền nghiệp vụ** (thêm hoặc bỏ nguyên khối):
   - `weekday`: 7 cột thứ trong tuần (lịch mổ và cấp phát theo tuần)
   - `holiday`: `holiday`, `holiday_x_weekday` (ngày lễ dài)
   - `holiday_window`: `week_before_holiday`, `week_after_holiday` (tuần trước và sau lễ)
   - `short_lags`: `dev_lag_2`, `dev_lag_3` (quán tính ngắn hạn)
   - `medium_lags`: `dev_lag_7`, `dev_lag_14`, `dev_lag_28`, `dev_roll_mean_28` (chu kỳ 1–4 tuần)
   - `weather`: `exog_max_temp`, `exog_min_temp`, `exog_rainy` (thời tiết ngày hôm trước)
3. Mỗi vòng, thử thêm từng nhóm còn lại trên năm 2017 (huấn luyện lại cuốn chiếu mỗi 30 ngày). Thêm nhóm làm **giảm pinball năm 2017 nhiều nhất** (cùng tiêu chí tối ưu điểm kiểm định như bước 2; không đặt thêm ngưỡng tự chọn). Dừng khi không còn nhóm nào giảm pinball năm 2017. Khoảng tin cậy 95% của từng vòng vẫn được tính và báo kèm để thấy rõ mức bất định.
4. Sau bước 2, bộ biến đã chọn của từng mô hình (cùng thông số đã dò) được so trực tiếp với hai biến ban đầu trên năm 2018 bằng khoảng tin cậy 95% (khối 14, kèm 7 và 28 ngày). Phép so này kiểm chứng lựa chọn có tổng quát sang năm khác hay không; nó không đổi bộ biến.

## Bước 2. Dò thông số và chấm mọi mô hình (dò trên 2017, chấm trên 2018)

1. Mỗi mô hình có đúng 12 cấu hình, với lưới đặt lại cho cỡ mẫu 337–702 ngày (tăng `min_samples_leaf=10` / `min_child_samples=10` / `min_child_weight=5`, lưới cây `50/150/300 × 0,02/0,05 × 3/7` lá; ElasticNet `4 × 3` giá trị). Chọn cấu hình có pinball thấp nhất năm 2017.
2. Chấm cả bảy mô hình và mốc trung bình 7 ngày (`lookback_days: null`) trên năm 2018, huấn luyện lại mỗi 30 ngày.
3. Chạy kèm phép kiểm chứng bộ biến trên năm 2018 (so từng mô hình đã dò dùng bộ biến đã chọn với chính cấu hình đó chỉ dùng hai biến ban đầu) và tách riêng sai số trên những ngày nhu cầu cao vượt mức 2016–2017.
4. Mô hình khởi đầu chung của ba chính sách là mô hình có pinball thấp nhất năm 2018. Không mô hình nào bị loại khỏi danh sách.

Nếu khoảng tin cậy giữa mô hình đứng đầu và các mô hình khác chứa 0 thì phải nói rõ là chưa phân biệt được, dù vẫn dùng mô hình đứng đầu.

## Bước 3. Chọn nhịp huấn luyện lại (2018)

1. Chạy mô hình khởi đầu với nhịp 1, 3, 7, 30, 90 ngày và không huấn luyện lại.
2. Tìm nhịp có pinball thấp nhất trong năm nhịp có huấn luyện lại.
3. Chọn nhịp **thưa nhất** mà không kém rõ ràng so với nhịp đó, tức khoảng tin cậy của mức kém hơn vẫn chứa 0.

Không huấn luyện lại được báo kèm. Nếu nhịp được chọn không có lợi so với không huấn luyện lại thì ghi đúng như vậy. Các mô hình còn lại cũng được chạy với mọi nhịp để tham khảo, không dùng để chọn.

## Điều cần nói rõ khi báo cáo

- Nhóm đã xem kết quả năm 2017, 2018 và 2019 trong bản v1 và các nghiên cứu trước, nên bản v2 là thiết kế lại nền tảng có kiểm soát, không phải kiểm tra trên dữ liệu chưa từng thấy.
- Dù thiết kế v2 (mức nền `level_90`, nhóm biến miền nghiệp vụ, lưới cây mới) chỉ được thử và chốt trên dữ liệu 2016–2017 trước khi chấm 2018, động cơ sửa nền tảng xuất phát từ việc phát hiện lỗi ở v1 trên năm 2018.
- Bước 1 chọn biến bằng điểm pinball 2017 trước khi dò thông số; phép kiểm chứng trên 2018 sau bước 2 cho thấy rõ mô hình nào thực sự hưởng lợi từ bộ biến đã chọn.

## Thay đổi

- **24/12/2026, làm rõ bước 3, trước khi có kết quả của mô hình khởi đầu.** "Không kém rõ ràng" nghĩa là khoảng tin cậy của mức kém hơn không nằm hoàn toàn trên 0. Nếu cả khoảng nằm dưới 0 thì nhịp đó càng không phải là kém hơn, nên không bị loại. Lần rà soát code trước khi chạy phát hiện trường hợp này. Lúc đó mới có 4 trong 42 lượt chạy (Ridge, Lasso, ElasticNet, LightGBM với nhịp 1 ngày) và chưa có quyết định nào.
