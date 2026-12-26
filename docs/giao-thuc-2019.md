# Giao thức phát lại Production năm 2019

> Ngày 27/12/2026, sau khi đã biết kết quả, tên các thí nghiệm và mô hình trong cấu hình Production 2019 cùng cách ghi bản ghi đã được đổi; chạy lại cả năm từ kho trống cho đúng 447 dự báo, 22 cảnh báo và 19 sự kiện mô hình như cũ (chênh lệch lớn nhất 1,4 × 10⁻¹³ túi).

Mọi lựa chọn dưới đây được chốt trước đêm 2019 đầu tiên và chỉ dựa trên dữ liệu đến 31/12/2018. Tag `prod2019-protocol-v1` ghi commit, SHA-256 của cấu hình và dữ liệu, và mã của hai image được dùng.

Tên gọi của lần chạy: **phát lại Production theo giao thức cố định**. Đây không phải kiểm tra trên dữ liệu chưa thấy: ngày 06/12/2026 nhóm đã chạy một backtest và một lần phát lại 2019 với chính sách cũ hơn (commit `bebdd04`, `bb19072`, `7d37a41`).

## 1. Cấu hình

| Mục | Giá trị | Tệp |
|---|---|---|
| Dữ liệu | Zenodo 14651033, một bệnh viện, 01/01/2016–31/12/2019. Dự báo tổng tiểu cầu mỗi ngày cho ngày kế tiếp | `configs/public/zenodo_daily.yaml` |
| Model | `ridge_resq`: Ridge cho trung tâm, phân vị phần dư cho Q10, Q50, Q90. Ridge huấn luyện trên toàn bộ lịch sử trước đêm đó; phân vị phần dư lấy từ 365 ngày gần nhất | `configs/public/ops_zenodo_prod2019.yaml` |
| Đặc trưng | `roll_sum_7` (tổng 7 ngày trước), `holiday_x_weekday` | như trên |
| Hiệu chỉnh khoảng phục vụ | CQR cửa sổ trượt 56 ngày, γ = 0 | như trên |
| Ngày thiếu số liệu | Điền bằng số của 7 ngày trước. Ngày được điền không dùng để huấn luyện hay chấm điểm | `src/bloodcast/pipeline.py` |
| Huấn luyện lại | Chính sách `adaptive_6_retry`: mỗi 90 ngày, hoặc khi có ít nhất 6 trong 28 ngày thực tế vượt cận trên; hai lần cách nhau ít nhất 14 ngày; xét lại khi cảnh báo còn mở. Cả 90 và 14 ngày đều tính từ lần xét gate gần nhất, kể cả lần không đạt | `configs/public/ops_zenodo_prod2019.yaml` |
| Quality gate | 28 ngày gần nhất mà champion chưa thấy khi huấn luyện, nên ngắn hơn 28 ngày ngay sau một lần thay model; ngày thiếu số liệu không được chấm. Ứng viên được kém champion tối đa 5% | như trên |
| Shadow | 14 ngày có số thực, ghép cặp với champion | như trên |

Khi huấn luyện lại, hệ thống dùng chính cấu hình của champion. Các ứng viên `proposed` trong `configs/public/zenodo_candidates.yaml` không thuộc giao thức này.

Cấu hình 2018 và 2019 chỉ khác ở các khóa liệt kê trong `tests/test_operations.py` (khoảng ngày chạy và ngày đo mức tham chiếu, số dòng dữ liệu được đọc, tên kho, tên model, tên thí nghiệm, thư mục kết quả, địa chỉ MLflow và nhãn nguồn dữ liệu trên màn hình).

## 2. Các quyết định và căn cứ

| | Lựa chọn | Lý do | Bằng chứng 2018 |
|---|---|---|---|
| Q1 | Bỏ ba cột thời tiết | Không cho thấy ảnh hưởng đáng kể | Không mô hình nào trong 7 mô hình được sàng lọc biến chọn chúng |
| Q2 | Giữ cách điền "cùng thứ tuần trước" | Chỉ đổi nếu kém rõ rệt: kém hơn 1% **và** thua ít nhất 8/12 tháng | Bỏ số của ngày đầu mỗi tháng, điền lại rồi chấm 28 ngày sau: cách này làm pinball tăng 0,16% so với chuỗi đủ số; trung vị bốn tuần cùng thứ 0,07%; ngày hôm trước 0,50%. Kém cách tốt nhất 0,09%, thua 6/12 tháng: giữ (`reports/zenodo_imputation_sensitivity.csv`) |
| Q3 | Không đặt trần 28 ngày lịch cho shadow | Năm 2019 thiếu đúng một ngày (01/03), nên 14 ngày ghép cặp mất nhiều nhất 15 ngày lịch. Trần không thể có tác dụng | Không cần |
| Q4 | Model khởi đầu là Ridge | Gradient boosting được chọn ban đầu theo chủ quan; kết quả 2018 cho thấy lựa chọn đó sai | Raw pinball: Ridge 3,976; các mô hình tuyến tính khác 3,98–3,99; ba mô hình cây 4,26–4,27. Phát lại cả hệ thống: served pinball 3,976 so với 4,095 của gradient boosting |
| Q5 | Trong gate, challenger được huấn luyện lại mỗi 7 ngày còn champion giữ nguyên | Giữ và nêu là giới hạn | Không đo |

Bốn mô hình tuyến tính gần như bằng nhau trên 2018. Kết quả đủ để chọn mô hình tuyến tính thay cho mô hình cây, không đủ để nói Ridge tốt hơn hẳn các mô hình tuyến tính còn lại.

### So sánh chính sách trên 2018, bắt đầu từ Ridge

365 ngày, cùng những ngày như nhau.

| Chính sách | Served pinball | Raw pinball | Độ phủ | Số lần vượt cận trên |
|---|---|---|---|---|
| `fixed` (không huấn luyện lại) | 4,022 | 4,004 | 79,7% | 52 |
| `scheduled` (90 ngày) | 3,984 | 3,982 | 79,2% | 46 |
| `adaptive_4` | 3,971 | 3,975 | 79,2% | 46 |
| `adaptive_6` | 3,976 | 3,978 | 80,0% | 42 |
| `adaptive_6_retry` (Production) | 3,976 | 3,978 | 80,0% | 42 |

| Chênh lệch served pinball (âm là tốt hơn) | Trung bình | Khoảng tin cậy 95% |
|---|---|---|
| `scheduled` − `fixed` | −0,038 | −0,101 đến 0,005 |
| `adaptive_6_retry` − `scheduled` | −0,008 | −0,024 đến 0,003 |
| `adaptive_6_retry` − `fixed` | −0,046 | −0,110 đến −0,003 |

Hai khoảng đầu chứa 0. Dữ liệu 2018 không cho thấy huấn luyện lại theo cảnh báo tốt hơn lịch 90 ngày; nó chỉ cho thấy chính sách này không kém hơn, và tốt hơn không huấn luyện lại. `adaptive_4` có điểm thấp hơn một chút nhưng chênh lệch cũng nằm trong mức nhiễu, nên giữ lựa chọn đã chốt ngày 20/12.

`adaptive_6_retry` cho kết quả giống hệt `adaptive_6` trên 2018 vì phần thử lại chưa lần nào kích hoạt. Năm 2018 không cho biết phần này tốt hay xấu.

### Các thông số giữ nguyên

| Thông số | Quy tắc quyết định, đặt trước khi chạy lại | Kết quả chạy lại |
|---|---|---|
| Hiệu chỉnh 56 ngày, γ = 0 | Đổi nếu cách khác tốt hơn ít nhất 1% và độ phủ không xa 80% hơn | Cách có điểm tốt nhất trong 24 cách (cửa sổ 182 ngày) chỉ hơn 0,3% (3,979 so với 3,990) và độ phủ xa 80% hơn (77,2% so với 79,7%): giữ. Với Ridge, hiệu chỉnh không làm pinball tốt lên (để nguyên là 3,984); nó đưa độ phủ từ 76,4% lên 79,7% |
| Lịch 90 ngày | Đổi nếu 30 hoặc 180 ngày tốt hơn ít nhất 1% | Raw pinball: 30 ngày 3,979; 90 ngày 3,978; 180 ngày 3,985; không huấn luyện lại 4,004: giữ |
| Ngưỡng cảnh báo (6 lần trong 28 ngày; 1,5; 0,15) | Giữ, chỉ báo cáo | Hai ngưỡng 1,5 và 0,15 do nhóm tự đặt. Trên năm 2017, là năm tham chiếu, cửa sổ 28 ngày vượt mức 1,5 trong 47 ngày và mức 0,15 trong 33 ngày. Trên bản phát lại 2018 không hiệu chỉnh khoảng, cảnh báo sai số không mở lần nào, cảnh báo độ phủ mở 4 lần, tổng 26 ngày (MLflow bàn làm việc, thí nghiệm `zenodo-2018-alert-thresholds`) |
| Chính sách `adaptive_6_retry` | Đổi nếu kém `scheduled` hơn 1% | Tốt hơn 0,2%: giữ |
| Gate 28 ngày, 5%; shadow 14 ngày; cách nhau 14 ngày | Giữ | Khoảng cách 14 ngày và mức 5% chưa có căn cứ từ dữ liệu |

Các mức 1%, 2% và 8/12 tháng dùng để ra quyết định là do Claude đề xuất và nhóm chấp nhận, không suy ra từ dữ liệu.

## 3. Cách chạy

- Một commit và một cặp image cho cả năm, đúng cặp đã qua tổng duyệt 2018. Máy chủ khởi động lại với nhân hệ điều hành khác thì vẫn là bản phát hành đó; hệ thống ghi lại lần đổi và gói kết quả nêu rõ.
- Kho Production bắt đầu trống. Lệnh: `./demo up --image ID --grafana-image ID --seconds 20`, đúng một lần. Hệ thống đo mức tham chiếu trên 2018, rồi chạy từng đêm từ 01/01/2019 đến 31/12/2019. Mỗi đêm chỉ thấy số liệu đã có tới đêm đó.
- Nhịp chạy: 20 giây mỗi đêm, dùng chung cho tổng duyệt 2018 và lần chạy 2019, không đổi giữa chừng. Không bỏ hay gộp đêm, không tắt trace hay phép kiểm tra. Số đo trên bản sao tách biệt ngày 22/12/2026 (commit `0028428`, đủ năm 2018, 5 đêm train lại): khoảng cách giữa hai lần bắt đầu có trung vị 20,0 giây, bách phân vị 95 là 24,1 giây, lớn nhất 29,7 giây; một đêm chạy có trung vị 3,2 giây, lớn nhất 16,6 giây.
- Không can thiệp bằng tay trong khi chạy. Lỗi hạ tầng thì sửa hạ tầng rồi chạy tiếp, có ghi lại. Lỗi trong code thì dừng, ghi lý do, và người phụ trách quyết định chạy lại từ đầu hay chạy tiếp kèm công bố.
- Không chỉnh gì theo kết quả 2019. Kết quả được báo cáo nguyên như vậy, dù tốt hay xấu.
- SQLite là lịch sử chính thức. Prometheus chỉ để theo dõi trực tiếp: nó giữ 15 ngày và gắn giờ thật lúc chạy, không phải ngày 2019.

## 4. Cách đánh giá

| Mục | Giá trị |
|---|---|
| Chính sách | `adaptive_6_retry` (Production, đọc từ bản xuất đã kiểm chứng), `scheduled`, `fixed`, `ma7` |
| `scheduled`, `fixed` | Phát lại từ cùng cấu hình, không có cảnh báo kích hoạt; `fixed` không có cả lịch |
| `ma7` | Trung bình 7 ngày với phân vị phần dư, cập nhật 30 ngày một lần, không hiệu chỉnh khoảng |
| Thước đo chính | Served pinball, trung bình ba phân vị. `ma7` dùng khoảng của chính nó |
| Báo kèm | Raw pinball, độ phủ, MAE, độ rộng khoảng |
| Cặp chính | `scheduled − fixed`, `adaptive_6_retry − scheduled` |
| Cặp phụ | `adaptive_6_retry − ma7`, `adaptive_6_retry − fixed` |
| Khoảng tin cậy | Block bootstrap ghép cặp 95%, khối 14 ngày; độ nhạy 7 và 28 ngày; 2.000 lần lấy mẫu, seed 42 |
| Số ngày chấm | 364: mọi ngày trừ 01/03 không có số thực. Giám sát hằng đêm chấm 363, vì sau 31/12 không còn đêm nào để chấm ngày đó |

Kết quả chỉ được tính sau khi bản xuất qua đủ 19 phép kiểm chứng độc lập. Cách tái lập: [tai-lap.md](tai-lap.md).

Bốn phân tích của báo cáo 20/12 (điểm đổi mức, nhịp huấn luyện lại, chỉnh trung vị, cảnh báo theo độ lớn) nằm ngoài giao thức này. Phương pháp của chúng được chốt riêng trong [phan-tich-bo-sung-2018.md](phan-tich-bo-sung-2018.md) và không đổi model hay chính sách của năm 2019.

## 5. Giới hạn

- Một bệnh viện ở Nam Ninh, Trung Quốc (theo bài báo đi kèm bộ dữ liệu, Liang và cộng sự 2026); không suy ra cho bệnh viện khác. Bộ dữ liệu không ghi đơn vị đo.
- Phát lại nhanh hơn thời gian thật. Kết quả không chứng minh hệ thống chạy liên tục một năm hay nhân viên đã dùng nó.
- Năm 2019 đã được xem một lần (đầu trang).
- Trong gate, challenger được cập nhật mỗi 7 ngày còn champion thì không, nên phép so sánh có thể lợi cho challenger.
- Cảnh báo chỉ hiện trên màn hình, không gửi ra ngoài và không lưu ai đã xử lý.
- Prometheus chỉ thu số đo từ API, không thu từ các dịch vụ khác hay máy chủ.
