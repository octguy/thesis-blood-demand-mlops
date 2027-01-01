# Mỗi bước vận hành thay đổi điều gì?

Trong 48 tình huống nhập sai trên chuỗi tiểu cầu, nếu rà soát vào thứ Hai, 190 trong 336 dự báo khác với lượt không có lỗi. Sửa ngay các trường hợp vượt ngưỡng và giữ lịch rà soát đưa con số này xuống 47. Bỏ lịch rà soát thì còn 88. Khi nhu cầu thực sự thay đổi trong mô phỏng, việc xét lại mô hình không làm thay đổi dự báo nào trong 1.620 lượt trên hai chuỗi.

Các phép thử dưới đây có mục tiêu và đối chứng riêng. Không cộng số dự báo lệch, lượt thiếu, thao tác và giây CPU thành một điểm. Chưa có số liệu thực địa để gán chi phí cho từng loại.

## Một lỗi nhập liệu ảnh hưởng bao lâu?

Nhóm dùng Huber giữ nguyên trọng số, cập nhật đặc trưng hằng đêm. Ngày 15 mỗi tháng, nhóm thử riêng bốn lỗi trên cùng số thực tế, lần lượt thay bằng 0, nhân 10, chia 10 và tăng 30%, làm tròn đến số nguyên. Mỗi lần chỉ thay một số. So sánh bảy dự báo ngày kế tiếp với chính mô hình đó trên dữ liệu gốc. Mỗi chuỗi có 48 lần thử, mỗi chính sách có 336 lượt cần dự báo.

| Cách xử lý | Lệch / thiếu trên tiểu cầu | Lệch / thiếu trên thuê xe | Thời gian phát hiện trung bình, ngày (tiểu cầu / xe) |
|---|---:|---:|---:|
| Chỉ rà soát sáng thứ Hai | 190 / 0 | 164 / 0 | 4,00 / 3,42 |
| Chỉ dựa vào cảnh báo, sửa ngay | 88 / 0 | 84 / 0 | 0 / 0 trong số phát hiện được |
| Chỉ dựa vào cảnh báo, chặn đến thứ Hai mới sửa | 88 / 143 | 84 / 123 | 0 / 0 trong số phát hiện được |
| Sửa ngay theo cảnh báo và rà soát thứ Hai | 47 / 0 | 41 / 0 | 1,02 / 0,85 |

**Lệch** nghĩa là kết quả sau làm tròn thay đổi. Mức thay đổi có thể làm dự báo gần hoặc xa số thực tế hơn. **Thiếu** là lượt bị chặn trong lúc chờ sửa. Khi sửa xong, mô hình dùng lịch sử đã sửa. Giả định người rà soát tìm ra toàn bộ lỗi còn sót của các tối trước đó sau 1–7 đêm. Nếu chỉ dùng cảnh báo, lỗi lọt qua ngưỡng tồn tại suốt bảy ngày theo dõi. Thời gian phát hiện không bao gồm trường hợp bỏ sót.

Hệ thống hỏi lại nếu tổng bằng 0, thấp hơn 1/5 hoặc cao hơn 5 lần mức nền 90 ngày trước đó. Quy tắc này phát hiện 35/48 lỗi tiểu cầu và 36/48 lỗi thuê xe. Hệ thống bỏ sót cả 24 trường hợp tăng 30%. Riêng loại lỗi này, trên tiểu cầu, nếu bỏ kiểm tra thứ Hai thì số dự báo lệch tăng từ 46 lên 81. Trên dữ liệu gốc cũng có 3/364 và 5/366 ngày cần xác nhận. Đây là yêu cầu kiểm tra, chưa có căn cứ coi các số gốc là sai.

Nghiên cứu chính với 60 lỗi thuộc năm loại trên tiểu cầu năm 2019 có cách tính và mô hình riêng, dùng quy tắc hỏi số 0 hoặc trên 5 lần mức nền. Kết quả 228 và 0 của nghiên cứu đó không cùng mẫu với bảng này.

Đối chiếu [từng lỗi](../reports/thesis_study/exploratory/ops_value/faults.csv), [theo loại](../reports/thesis_study/exploratory/ops_value/fault_summary.csv), [tổng](../reports/thesis_study/exploratory/ops_value/fault_totals.csv) và [lượt cần xác nhận](../reports/thesis_study/exploratory/ops_value/flags.csv). Cột `total_change` cộng độ lệch tuyệt đối của các dự báo đã phát hành theo đơn vị của từng chuỗi.

## Khi nhu cầu thay đổi, hệ thống phản ứng ra sao?

Nhóm dùng cùng nhánh dự báo một ngày trên hai nguồn công khai. Tiểu cầu Zenodo dùng dữ liệu 2016–2018 để khởi tạo và phát lại 365 đêm năm 2019, có 364 ngày chấm được. Lượt thuê xe UCI dùng năm 2011 để khởi tạo và chấm cả 366 ngày năm 2012. Huber dự báo phần dư tương đối so với trung bình trượt 90 ngày. Tất cả các cách đều cập nhật mức nền và đặc trưng theo dữ liệu đến hết hôm trước. Nhóm so giữ trọng số, huấn luyện lại mỗi 90 ngày và tự chọn có nhiều Challenger. Phép thử này tách riêng khỏi phép so Gradient Boosting trên xe đạp trong khóa luận.

Tại đầu tháng 5, 7 và 9, nhóm sao chép trạng thái trước khi thấy số liệu ngày đầu. Mỗi mốc có ba kịch bản kéo dài 90 ngày, tăng ngay 30%, giảm ngay 30% hoặc tăng đều trong 28 ngày đến 30% rồi giữ mức tăng. So với cùng đoạn trên chuỗi gốc. Các đoạn chồng lấn và chung lịch sử nên không coi là các mẫu độc lập.

| Chỉ số trên 9 đoạn biến động mỗi chuỗi | Tiểu cầu | Thuê xe |
|---|---:|---:|
| Đoạn có xét lại do sai số | 5/9 | 8/9 |
| Độ trễ trung vị đến lần xét đầu trong số đó | 50 ngày | 20 ngày |
| Đoạn đạt lại mốc sai số, tự chọn và cố định | 9/9 | 8/9 |
| Trung vị đến ngày xác nhận trong số đạt | 26 ngày | 34 ngày |
| Đoạn đạt lại mốc nếu huấn luyện theo lịch | 9/9 | 9/9 |
| Trung vị đến ngày xác nhận khi theo lịch | 33 ngày | 35 ngày |
| MAE trung bình 9 đoạn, cố định và tự chọn | 13,11 túi | 826,38 lượt |
| MAE trung bình 9 đoạn, theo lịch | 13,10 túi | 818,42 lượt |

**Xét lại do sai số** chỉ tính lần ghi `review=error`. Khi đủ lịch sử, không có đợt chạy thử và đến thời điểm được xét, MAE 28 kỳ gần nhất phải vượt 125% MAE của 28 kỳ liền trước. Các lượt theo lịch không tính vào đây. Độ trễ tính từ đầu đoạn đến lúc ra quyết định. Cả hai chuỗi gốc đều có 2/3 đoạn mở xét do sai số. Một lần mở xét chưa xác định được nguyên nhân thay đổi.

**Đạt lại mốc sai số** được tính riêng cho từng cách. WAPE bằng tổng sai số tuyệt đối chia tổng nhu cầu. Mốc là WAPE của 56 ngày ngay trước khi thay đổi. Sau lần đầu WAPE trượt 14 ngày vượt mốc, nhóm tìm bảy ngày liên tiếp chỉ số này bằng hoặc dưới mốc. Ghi số ngày từ đầu đoạn đến hết ngày thứ bảy, để trống nếu chưa đạt sau 90 ngày. Không lấy hiệu hai trung vị vì mẫu số khác nhau.

Không có lần thăng hạng hay quay về phiên bản trước trong các đoạn biến động. Cả 18 × 90 dự báo tự chọn trùng với Huber cố định. Mức nền và đặc trưng vẫn thay đổi khi trọng số giữ nguyên. Chưa thể quy việc sai số giảm lại cho quy trình xét Challenger.

Xem [từng ngày](../reports/thesis_study/exploratory/ops_value/daily.csv), [từng đoạn](../reports/thesis_study/exploratory/ops_value/episodes.csv) và [tổng hợp](../reports/thesis_study/exploratory/ops_value/drift.csv). Các đoạn gốc lấy từ năm phát lại, không chép lại trong bảng ngày.

## Chi phí máy và công của người

Ba lượt chạy trong bộ nhớ trên năm gốc cho cùng dự báo và quyết định. Mỗi cấu hình được tính cả thời gian CPU tạo đặc trưng, khởi tạo, dự báo, chấm và xét mô hình nếu có. Cột cuối là kích thước lớn nhất của trạng thái nhánh khi mã hóa JSON gọn, chưa tính cơ sở dữ liệu, nhật ký hay RAM.

| Chuỗi và cách chạy | MAE | Giây CPU cả năm | Dự báo Challenger | Byte trạng thái |
|---|---:|---:|---:|---:|
| Tiểu cầu, cố định | 14,25 | 3,15–3,32 | 0 | 7 840 |
| Tiểu cầu, theo lịch | 14,34 | 3,15–3,30 | 0 | 7 739 |
| Tiểu cầu, tự chọn | 14,25 | 10,15–10,80 | 136 | 14 970 |
| Thuê xe, cố định | 757,69 | 3,18–3,29 | 0 | 8 544 |
| Thuê xe, theo lịch | 752,32 | 3,16–3,27 | 0 | 8 415 |
| Thuê xe, tự chọn | 757,69 | 9,39–9,93 | 490 | 15 856 |

Phép đo bỏ qua đồng bộ giữa các tầm, tính khoảng, lưu trữ và mạng. Phát lại đầy đủ 365 đêm năm 2019 ở nghiên cứu chính, tính cả thiết lập, mất 20,4 giây với ML đơn giản và 347,7 giây với C. Đó là thời gian chạy chương trình, không quy đổi ra hóa đơn AWS.

**Thao tác.** Từ [kịch bản T7](../reports/thesis_study/robustness/t7_scenarios.csv) năm 2019, giả sử công xử lý từng lỗi cộng dồn, với n lỗi dữ liệu, A kiểm tra tuần cần 53 + 2n thao tác và C cần 2 + 3n. Số gốc đã tính ngày thiếu thật. Với 12 lỗi, C cần ít hơn 39 thao tác. Hai cách bằng nhau ở 51 lỗi. Với 60 lỗi, C cần thêm 9 thao tác. [Bảng tính](../reports/thesis_study/exploratory/ops_value/actions.csv) dùng giao thức nghiên cứu chính, chưa đo cách kết hợp ở bảng đầu, thời gian nhân viên hay tần suất lỗi thật.

**Phục hồi dịch vụ.** Trong [ba lần ngắt trước khi ghi](../reports/thesis_study/robustness/o2_drill2_fixed.csv) trên bản sao PostgreSQL và kho mô phỏng S3, từ lúc gọi lại đến khi có dự báo mất 16,609–22,108 giây. Tính từ đầu diễn tập, gồm chờ hết khóa, mất 902,430–908,876 giây. Đây là số đo đã có trên bản sao. Chưa đo phát hiện và chẩn đoán thực tế trên AWS.

## Tái lập

Dùng Python 3.12 và thư viện đã khóa của bản mã chứa [chương trình đo](../tools/measure_ops.py). Lấy tệp CSV [Zenodo 14651033](https://zenodo.org/records/14651033) theo phần tải dữ liệu của [hướng dẫn](tai-lap.md) và tệp ZIP [UCI Bike Sharing, H. Fanaee-T, CC BY 4.0](https://doi.org/10.24432/C5W894). Chương trình kiểm tra SHA-256 cả hai đầu vào. Chạy tại gốc kho với thư mục đầu ra mới.

```bash
export PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python tools/measure_ops.py data/external/All16-19_feature+demand.csv /tmp/bike.zip /tmp/ops-run-1
.venv/bin/python -m pytest -q tests/test_measure_ops.py
```

Tạo thư mục đầu ra khác cho mỗi lần đo. Các tệp [resources_first.csv](../reports/thesis_study/exploratory/ops_value/resources_first.csv), [resources.csv](../reports/thesis_study/exploratory/ops_value/resources.csv) và [resources_repeat.csv](../reports/thesis_study/exploratory/ops_value/resources_repeat.csv) lưu ba lượt đo năm gốc theo thứ tự. Thời gian phụ thuộc máy. Hai lượt chạy đủ bốn cách xử lý lỗi cho cùng toàn bộ bảng ngoài thời gian CPU. Kiểm thử còn đối chiếu 1.092 dự báo tiểu cầu có nhãn với kết quả nhánh một ngày đã công bố.
