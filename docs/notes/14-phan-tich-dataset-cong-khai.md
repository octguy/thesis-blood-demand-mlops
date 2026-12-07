# Phân tích sâu các dataset công khai

> Tiếp nối [tài liệu 13](13-tong-quan-dataset-zenodo-va-bai-bao.md) (03/12/2026). Tài liệu 13 đã mô tả dataset Zenodo (hình dạng, cột, đặc điểm nhu cầu, cách tác giả chia dữ liệu, code). Tài liệu này đào sâu thêm Zenodo và phân tích 3 nguồn công khai khác: Malaysia, Ghana, và hai bộ trên Kaggle/GitHub.
> Mọi con số do script tính, đọc thẳng từ file gốc: [`06_eda_zenodo_sau.py`](../../notebooks/06_eda_zenodo_sau.py), [`07_eda_malaysia_co_so.py`](../../notebooks/07_eda_malaysia_co_so.py), [`08_eda_ghana.py`](../../notebooks/08_eda_ghana.py). Chỉ mô tả dữ liệu: không train model, không thử chính sách đặt hàng, không chọn tham số nào trên năm 2019 của Zenodo.
> Quy ước như tài liệu 13: số có ghi *(tự tính)* là do mình tính; số không ghi chú là số bài báo hoặc nguồn công bố; câu bắt đầu bằng **Nhận xét:** là đánh giá của mình.
> Dữ liệu tải ngày 03/12/2026 vào `data/external/` (không commit), mã SHA-256 ghi trong file `SHA256SUMS` cạnh dữ liệu.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–13 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Kurtosis / Kurtosis thừa | | Đo độ "dày đuôi" của phân phối: kurtosis thừa = 0 là giống phân phối chuẩn; càng lớn thì càng nhiều ngày cực cao hoặc cực thấp |
| Level shift | | Chuỗi nhảy lên (hoặc xuống) một mức mới rồi ở luôn đó, ví dụ số lượt hiến tiểu cầu tăng từ 10 lên 17/ngày từ năm 2020 |
| MAD / Robust z-score | Median absolute deviation | MAD là trung vị của độ lệch so với trung vị, ít bị vài ngày bất thường kéo lệch hơn SD; robust z = độ lệch chia cho 1,4826·MAD, dùng để tìm ngoại lai |
| Negative binomial | | Phân phối cho số đếm (0, 1, 2…) cho phép phương sai lớn hơn trung bình, nên khớp nhu cầu cấp cứu hơn Poisson |
| Trend-stationary | | Chuỗi dao động ổn định quanh một đường xu hướng; trừ xu hướng đi là thành chuỗi dừng, không cần lấy sai phân |

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| KPSS | Kwiatkowski–Phillips–Schmidt–Shin | Kiểm định tính dừng "ngược" với ADF: giả thuyết gốc là chuỗi **dừng**; dùng cùng ADF để kiểm tra chéo |
| SSE | Sum of squared errors | Tổng bình phương sai số; dùng để so hai cách khớp đường xu hướng, càng nhỏ càng khớp |
| Sup-F | | Cách kiểm định điểm gãy khi vị trí gãy được chọn bằng cách dò mọi tháng: lấy mức cải thiện lớn nhất (F) rồi so với mức cải thiện lớn nhất mà dữ liệu **không có gãy** vẫn tạo ra được do ngẫu nhiên (ước bằng mô phỏng) |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Handoff | | File ghi chú bàn giao giữa hai phiên làm việc: trạng thái, quy tắc, việc còn dở |
| LICENSE | | File trong repo ghi giấy phép: người khác được dùng code/dữ liệu đến đâu; repo không có file này thì chưa rõ có được dùng lại không |
| MIT License | | Một loại giấy phép rất thoáng: được dùng, sửa và phân phối lại tự do, chỉ cần giữ dòng ghi bản quyền |
| SHA-256 | | "Dấu vân tay" của một file: chỉ cần file đổi 1 byte là chuỗi này đổi, nên dùng để chắc chắn đang phân tích đúng file đã tải |
| VPS / PC | Virtual private server / Personal computer | VPS là máy chủ thuê trên mạng (repo đang nằm ở đây); PC là máy tính cá nhân của người dùng |

---

## 0. Đọc nhanh

1. **Zenodo, phân phối:** `D1` (cấp cứu) khớp phân phối **negative binomial** gần như hoàn hảo (chi² 8 so với 1.798 của Poisson). Tổng nhu cầu vẫn dao động mạnh hơn Poisson ngay cả khi so trong cùng năm, tháng và thứ, và có **đuôi dày** (nhiều ngày rất cao hoặc rất thấp hơn phân phối chuẩn dự đoán). → Khoảng dự báo giả định phân phối chuẩn sẽ hẹp quá.
2. **Zenodo, mùa vụ theo tháng gần như không lặp lại giữa các năm** (tương quan hệ số tháng giữa các năm chỉ 0,22). Thứ trong tuần thì lặp lại đều nhưng yếu: thứ Năm cao nhất, thứ Hai thấp nhất, chênh khoảng 10%. **Tết là mùa vụ duy nhất chắc chắn.**
3. **Zenodo, Tết từng ngày:** ngày giáp Tết và mùng 1 nhu cầu chỉ còn **5–25%** mức bình thường, nhưng **3–4 ngày trước Tết tăng lên 1,6–2,9 lần**. Tính cả 26 ngày quanh Tết thì phần hụt chỉ bằng 0,4–6,3 ngày bình thường: nhu cầu **dời sang trước Tết** chứ không mất đi.
4. **Zenodo, gộp theo chu kỳ:** tổng 2–7 ngày dao động mạnh hơn mức "các ngày độc lập" 1,2–1,7 lần. Cộng P95 từng ngày thì cao hơn P95 thật của cả chu kỳ 5–10%. Cả hai đều ảnh hưởng trực tiếp đến target theo chu kỳ ở [tài liệu 12](12-de-xuat-target-chu-ky-dat-mau.md).
5. **Đính chính tài liệu 13:** ngày thấp bất thường là **23/06/2017** (tổng = 2), không phải 17/06/2017. Cột ngày gốc trong file `All17-19` xác nhận.
6. **Malaysia:** ngoài file toàn quốc đã xem ở tài liệu 03 còn có file **22 cơ sở** và **13 bang** từ 2006, mỗi ngày tách theo nhóm máu, địa điểm, loại hiến (có **tiểu cầu gạn tách**), đối tượng, người hiến mới/cũ. Các cột cộng khớp nhau gần như 100%. Đây vẫn là **nguồn cung**, không phải nhu cầu. Repo GitHub **không có file giấy phép**.
7. **Malaysia, tiểu cầu gạn tách:** khoảng 17 lượt/ngày toàn quốc, **83% ở một cơ sở** (Pusat Darah Negara). Gần như **không thu vào Chủ nhật** (1,1 so với khoảng 20 ngày thường). Năm 2020 tăng vọt từ khoảng 10 lên 17 lượt/ngày rồi giữ nguyên, **đúng lúc tổng lượt hiến giảm 36% vì COVID-19**.
8. **Malaysia, ngày lễ:** ngày thấp nhất của mỗi năm 2015–2025 đều rơi vào **Hari Raya Aidilfitri** (đã đối chiếu lịch nghỉ chính thức: 11/11 năm), một ngày lễ theo âm lịch, mỗi năm sớm hơn khoảng 11 ngày. Đây là trường hợp tương tự Tết: ngày lễ trôi so với lịch dương.
9. **Ghana:** **93 tháng**, khớp đúng bài báo về giá trị thiếu (13 tháng, 11 khoảng, trung bình 1,18). Có thêm cột **`QTY_SUPPLIED`** mà bài báo không nhắc tới; cột này cao hơn nhu cầu ở 86% số tháng. Không tái lập được ADF −4,305, và **kết luận "chuỗi dừng" đổi theo cách kiểm định**. Tự tương quan rất yếu (lag 1 = 0,25).
10. **Kaggle "Blood Demand Dataset":** trang trả lỗi 404 ngày 03/12/2026. **BloodBank-AI:** repo không có file dữ liệu; README tự ghi dữ liệu "không phải dữ liệu thật đã kiểm chứng". Cả hai loại khỏi danh sách.

---

## 1. Zenodo 14651033: phân tích sâu

Đọc tài liệu 13 mục 2 trước. Phần này chỉ thêm những gì tài liệu 13 chưa có. Script: [`06_eda_zenodo_sau.py`](../../notebooks/06_eda_zenodo_sau.py).

### 1.1 Phân phối của `D1` (cấp cứu)

Số ngày theo giá trị `D1`, so với số ngày mà hai phân phối dự đoán *(tự tính)*:

| `D1` | 0 | 1 | 2 | 3 | 4 | 5 | ≥ 6 | chi² |
|---|---|---|---|---|---|---|---|---|
| Quan sát | 816 | 316 | 166 | 70 | 32 | 32 | 28 | |
| Poisson (TB 0,923) | 580 | 535 | 247 | 76 | 18 | 3 | 1 | 1.798 |
| Negative binomial (r = 0,67) | 817 | 318 | 154 | 79 | 42 | 23 | 28 | **8** |

- Poisson đoán quá ít ngày bằng 0 và quá ít ngày rất cao. Negative binomial khớp gần như từng cột.
- Theo năm: tỷ lệ ngày `D1` = 0 giảm từ 63% (2016) xuống 47% (2019), trung bình tăng từ 0,63 lên 1,22.
- **Nhận xét:** nếu muốn dự báo riêng `D1` thì phải dùng phân phối cho số đếm overdispersed (negative binomial), không dùng phân phối chuẩn. Nhưng `D1` chỉ chiếm 1,0–1,6% tổng mỗi năm.

### 1.2 Tổng nhu cầu: dao động có thật, không chỉ do xu hướng

Tài liệu 13 tính var/mean của cả 4 năm = 6,86. Một phần là do xu hướng tăng. Khi so trong từng nhóm nhỏ *(tự tính)*:

| So trong | var/mean (trung vị) |
|---|---|
| Từng năm | 5,76 |
| Từng (năm, tháng) | 3,72 |
| Từng (năm, tháng, thứ) | 2,85 |

- Ngay cả khi cùng năm, cùng tháng, cùng thứ, dao động vẫn gấp khoảng 3 lần Poisson.
- Phần dư sau khi trừ trung bình (năm, tháng): SD 17,9, skew 0,95, **kurtosis thừa 6,99**. Phân phối chuẩn có kurtosis thừa 0, nên chuỗi này có nhiều ngày cực đoan hơn hẳn.
- **Nhận xét:** khoảng dự báo kiểu "trung bình ± 1,96·SD" sẽ quá hẹp ở hai đầu. Dự báo phân vị trực tiếp (như pipeline v2 đang làm, xem tài liệu 08) hợp với dữ liệu này hơn.

### 1.3 `D1` và `D2` gần như độc lập

- Tương quan ngày thô 0,11; sau khi trừ trung bình (năm, tháng) chỉ còn **0,04** *(tự tính)*.
- `D2` trung bình 66,7 khi `D1` = 0, và 71,2 khi `D1` > 0.
- **Nhận xét:** hôm có ca cấp cứu không kéo theo nhu cầu thường tăng hay giảm. Gộp `D1 + D2` không làm mất thông tin quan trọng.

### 1.4 Tính dừng

| Chuỗi | ADF (H0: không dừng) | KPSS (H0: dừng) |
|---|---|---|
| Tổng (thô) | −4,38, p < 0,001 | 3,22, p ≈ 0,01 |
| Tổng − TB từng năm | −9,68, p < 0,001 | 0,06, p ≈ 0,10 |
| Sai phân bậc 1 | −14,01, p < 0,001 | 0,09, p ≈ 0,10 |

*(tự tính; p của KPSS bị giới hạn trong khoảng 0,01–0,10 của bảng tra.)*

- Chuỗi thô: ADF bác bỏ "không dừng", KPSS lại bác bỏ "dừng". Hai kiểm định mâu thuẫn như vậy thường nghĩa là **chuỗi dừng quanh một xu hướng** (trend-stationary).
- Bỏ mức trung bình từng năm là đủ dừng; không cần lấy sai phân.
- **Nhận xét:** model chỉ cần bắt được mức nền đang tăng (ví dụ ETS có trend, hoặc feature trung bình trượt dài). Không cần ARIMA bậc d = 1.

### 1.5 Xu hướng

- Hồi quy trên 48 trung bình tháng: **+0,65 đơn vị/ngày mỗi tháng** (khoảng +7,8/năm) *(tự tính)*.
- Thử một điểm gãy (2 đoạn thẳng, mỗi đoạn ≥ 12 tháng): tốt nhất ở **06/2018**, độ dốc tăng từ +0,59 lên +1,25/tháng. Nhưng SSE chỉ giảm từ 3.537 xuống 3.314 (6%), nên **bằng chứng cho điểm gãy yếu**.
- Kiểm định sup-F *(tự tính, thêm 03/12/2026)*: F lớn nhất = 1,48; mô phỏng 2.000 chuỗi đường thẳng + nhiễu (có cùng độ lệch chuẩn và tự tương quan với phần dư thật, hệ số 0,07) cho ngưỡng 5% = 6,47, **p ≈ 0,86**. → **Không có bằng chứng điểm gãy**; một đường xu hướng tăng đều là đủ mô tả 2016–2019.
- Tăng so với cùng quý năm trước dao động rất rộng, từ −0% (Q1/2018) đến +26% (Q4/2019).
- **Nhận xét:** quý 4/2019 tăng 26%. Đây là cùng giai đoạn tháng 12/2019 có nhiều ngày rất cao (handoff mục 4.6 cũng thấy). Đoạn cuối chuỗi khó dự báo nhất vì xu hướng đang tăng nhanh lên.

### 1.6 Mùa vụ có lặp lại giữa các năm không

**Hệ số tháng** (TB tháng / TB năm) *(tự tính)*:

| Năm | T1 | T2 | T3 | T4 | T5 | T6 | T7 | T8 | T9 | T10 | T11 | T12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2016 | 0,85 | 0,96 | **1,32** | 1,11 | 0,99 | 1,01 | **0,58** | 1,18 | 1,01 | 0,98 | 0,98 | 1,04 |
| 2017 | 0,98 | 0,92 | 1,14 | 1,06 | 0,94 | 1,00 | 1,07 | 0,94 | 0,96 | 0,99 | 1,08 | 0,92 |
| 2018 | 1,01 | 0,74 | 1,03 | 1,14 | 1,10 | 0,95 | 0,97 | 0,92 | 1,00 | 0,94 | 0,97 | 1,22 |
| 2019 | 1,10 | 0,79 | 1,03 | 0,99 | 0,91 | 0,90 | 0,93 | 0,97 | 0,93 | 0,97 | 1,19 | 1,28 |

- Tương quan hệ số tháng giữa các cặp năm: trung bình **0,22**, thấp nhất 0,10. Bỏ tháng 1–2 (nơi có Tết) còn 0,12.
- Tháng 7/2016 chỉ bằng 0,58 mức năm, các năm khác tháng 7 bình thường. Chưa rõ lý do (sự cố, thiếu dữ liệu ghi nhận, hay thay đổi cách cấp phát).
- **Hệ số thứ** lặp lại đều hơn: thứ Năm cao nhất mọi năm (1,03–1,09), thứ Hai hoặc thứ Ba thấp nhất (0,93–0,95). Chênh lệch nhỏ, khoảng 10–15%.
- **Nhận xét:** feature "tháng" ở dữ liệu này chủ yếu học nhiễu của từng năm, trừ tháng có Tết. Feature "ngày lễ" (khoảng cách tới Tết) đáng giá hơn feature tháng. Tài liệu 13 thấy tháng 12 cao nhất, nhưng điều đó chỉ đúng ở 2018–2019.

### 1.7 Tết từng ngày

Tỷ số = nhu cầu ngày đó / trung vị cùng thứ cùng năm (1,00 = bình thường). Ngày 0 = mùng 1 Tết *(tự tính)*.

| Ngày | −5 | −4 | −3 | −2 | −1 | 0 | +1 | +2 | +3 | +5 | +7 | +10 | +14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2016 | 0,91 | **2,87** | 0,86 | 1,38 | 0,25 | 0,64 | 0,20 | 0,19 | 0,72 | 0,48 | 0,91 | 1,07 | 0,95 |
| 2017 | 1,07 | 0,97 | **1,55** | 1,21 | 0,06 | 0,05 | 0,40 | 0,85 | 1,04 | 0,85 | 0,80 | 1,04 | 0,56 |
| 2018 | 0,87 | 0,94 | **2,09** | 0,63 | 0,05 | 0,08 | 0,96 | 0,83 | 0,57 | 0,72 | 0,76 | 0,80 | 0,73 |
| 2019 | 0,76 | 1,69 | **2,25** | 0,88 | 0,12 | 0,07 | 0,36 | 0,56 | 0,70 | 1,00 | 0,92 | 0,50 | 0,69 |
| TB | 0,90 | 1,62 | 1,69 | 1,02 | **0,12** | **0,21** | 0,48 | 0,61 | 0,76 | 0,76 | 0,85 | 0,85 | 0,73 |

- **Trước Tết 3–4 ngày** có một ngày tăng 1,6–2,9 lần ở cả 4 năm. Tài liệu 13 chỉ thấy rõ ở 2016 và 2019 vì lấy trung bình cả 7 ngày; nhìn từng ngày thì năm nào cũng có.
- **Ngày giáp Tết và mùng 1:** còn 5–25% mức bình thường.
- **Sau Tết** hồi lại chậm: đến ngày +14 vẫn chỉ khoảng 0,7 ở 2017–2019.
- Cộng phần hụt trong 26 ngày (−10 đến +15): 2016 là 0,4, 2017 là 3,2, 2018 là 6,3, 2019 là 4,8 "ngày bình thường". Phần lớn lượng giảm trong kỳ nghỉ được bù bằng đợt tăng trước Tết.
- **Nhận xét:** đây là số **trung tâm máu ghi cho một bệnh viện** (tài liệu 15, mục 2.1). Nếu đây là lượng giao chứ không phải lượng truyền (chưa rõ), thì đợt tăng trước Tết nhiều khả năng là bệnh viện **dự trữ trước kỳ nghỉ**, không phải bệnh nhân dùng nhiều hơn. Một model chỉ có cờ "đang nghỉ Tết" sẽ bỏ sót đợt tăng này. Cần feature "số ngày đến Tết". Bệnh viện ở Việt Nam có Tết cùng thời điểm, nên đáng hỏi khoa Máu xem có dự trữ trước Tết không.

### 1.8 Ngoại lai

So với trung vị trượt 29 ngày (robust z = độ lệch chia cho 1,4826·MAD): có **16 ngày |z| > 4** và 32 ngày |z| > 3, trong khi phân phối chuẩn chỉ cho khoảng 4 ngày *(tự tính)*.

| Loại | Ngày (tổng nhu cầu) |
|---|---|
| Quanh Tết | 04/02/2016 (175), 27–28/01/2017 (4, 3), 25/01/2018 (95), 13/02/2018 (143), 15–16/02/2018 (4, 6), 01–02/02/2019 (142, 188) |
| Không phải lễ, rất thấp | **23/06/2017 (2)**, 26/09/2017 (16) |
| Không phải lễ, rất cao | 06/07/2017 (205), 26/11/2019 (156), 05/12/2019 (208), 13/12/2019 (186), 15/12/2019 (207) |

- **Đính chính tài liệu 13, mục 2.5:** tài liệu 13 ghi ngày thấp nhất là "17/06/2017 = 2". Đúng ra là **23/06/2017** (thứ Sáu). Cột ngày `日期` trong file `All17-19` ghi `2017/6/23`, khớp với ngày dựng lại. Ngày 17/06/2017 có tổng 66, bình thường.
- 09/03/2019 (tổng 4) không vượt ngưỡng |z| > 4, vì tháng 3/2019 có nhiều ngày dao động mạnh (độ lệch MAD lớn).
- **Nhận xét:** 10/16 ngày ngoại lai nằm quanh Tết, tức là có thể giải thích được bằng lịch. Nếu làm sạch ngoại lai một cách máy móc (như bài Ghana) thì sẽ xóa mất chính hiệu ứng Tết.

### 1.9 Gộp theo chu kỳ đặt máu

[Tài liệu 12](12-de-xuat-target-chu-ky-dat-mau.md) đề xuất dự báo tổng nhu cầu cho cả một chu kỳ giữa hai lần giao máu. Ở đây tính tổng của k ngày liên tiếp (tính trong từng năm để xu hướng không làm phình số liệu) *(tự tính)*:

| k ngày | TB | SD | CV | SD / (√k · SD ngày) | P95 tổng k ngày | k × P95 ngày | Chênh |
|---|---|---|---|---|---|---|---|
| 1 | 69,6 | 19,7 | 0,28 | 1,00 | 100,4 | 100,4 | 0% |
| 2 | 139,3 | 33,6 | 0,24 | **1,20** | 192,1 | 200,9 | +4,6% |
| 3 | 209,1 | 46,1 | 0,22 | **1,35** | 287,7 | 301,3 | +4,7% |
| 4 | 278,9 | 57,3 | 0,21 | 1,45 | 379,7 | 401,8 | +5,8% |
| 7 | 488,3 | 87,0 | 0,18 | **1,66** | 642,1 | 703,1 | +9,5% |

Đọc bảng:
- **CV giảm khi k tăng:** tổng nhiều ngày ổn định hơn từng ngày, nên dự báo theo chu kỳ dễ hơn tính theo tỷ lệ.
- **SD / (√k · SD ngày) > 1:** nếu các ngày độc lập thì SD của tổng k ngày bằng √k lần SD một ngày. Thực tế lớn hơn 1,2–1,7 lần, vì các ngày liền nhau hay cùng cao hoặc cùng thấp (ACF lag 1 = 0,55, tài liệu 13). Cách tính "cộng phương sai từng ngày" sẽ **đánh giá thấp rủi ro thiếu máu** của cả chu kỳ.
- **k × P95 ngày > P95 tổng k ngày:** cộng P95 của từng ngày thì **dư 5–10%** so với P95 thật của cả chu kỳ. Handoff đã cảnh báo điều này. Hai sai lệch trên đi ngược chiều nhau, nên không thể đoán trước kết quả cuối sẽ dư hay thiếu.
- **Nhận xét:** đây là lý do nên dự báo **thẳng tổng của chu kỳ** (hoặc mô phỏng nhiều đường đi theo ngày có giữ tự tương quan), như tài liệu 12 đề xuất. Không nên ghép từ các dự báo ngày.

---

## 2. Malaysia: hiến máu theo bang và theo cơ sở

Script: [`07_eda_malaysia_co_so.py`](../../notebooks/07_eda_malaysia_co_so.py). Tài liệu 03 đã xem file toàn quốc và vẽ biểu đồ; phần này xem các file chi tiết hơn.

### 2.1 Nguồn và giấy phép

| File | Nguồn | Dòng × cột | Từ → đến |
|---|---|---|---|
| `blood_donations.csv` | data.gov.my | 38.205 × 3 | 01/01/2006 → **02/12/2026** |
| `donations_facility.csv` | GitHub `MoH-Malaysia/data-darah-public` | 220.574 × 19 | 01/01/2006 → **28/10/2026** |
| `donations_state.csv` | như trên | 106.484 × 19 | như trên |
| `newdonors_state.csv`, `newdonors_facility.csv` | như trên | 106.484 × 13 (bang) | như trên |

- Giấy phép *(kiểm tra lại 03/12/2026)*:
  - Trang danh mục data.gov.my của `blood_donations` (toàn quốc) và `blood_donations_state` (theo bang, chỉ tách nhóm máu) ghi **CC BY 4.0**.
  - Repo GitHub `MoH-Malaysia/data-darah-public` chỉ có 4 file csv: **không có LICENSE, không có README**, GitHub không nhận ra giấy phép nào. data.gov.my **không có trang danh mục** cho file theo cơ sở.
  - README của repo `MoH-Malaysia/kkmnow-data` (repo dữ liệu dashboard của Bộ Y tế, giấy phép MIT) liệt kê `data-darah-public` trong mục **"Open Data repos"**, nhưng không ghi giấy phép cụ thể. Trang KKMNOW (`kkmnow.gov.my`) không còn truy cập được.
  - → Các file lấy từ GitHub (theo cơ sở, theo bang đủ cột, người hiến mới), **kể cả file bang dùng trong script 07**: Bộ Y tế gọi là dữ liệu mở, nhưng **không có văn bản cấp phép cụ thể**. Trước khi đưa số liệu từ các file này vào khóa luận nên hỏi Bộ Y tế Malaysia, hoặc chỉ dùng phần trùng với file data.gov.my (CC BY 4.0, chỉ cần ghi nguồn).
  - Lưu ý: chính tài liệu này (ghi chú nội bộ) đã trích nhiều con số từ các file GitHub. Khi chép sang khóa luận thì phải xét lại theo điểm trên.
- File GitHub cập nhật chậm hơn data.gov.my khoảng 5 tuần.
- File cũ trên PC (tải 29/11) không có trên VPS nên đã tải lại; số mới có thể khác vài ngày cuối.

### 2.2 Các cột (file cơ sở và file bang)

`date`, `hospital` (hoặc `state`), `daily` (tổng), và 5 cách chia của cùng tổng đó:
- nhóm máu: `blood_a`, `blood_b`, `blood_o`, `blood_ab`
- địa điểm: `location_centre`, `location_mobile` (tại trung tâm / lưu động)
- loại hiến: `type_wholeblood`, `type_apheresis_platelet`, `type_apheresis_plasma`, `type_other`
- đối tượng: `social_civilian`, `social_student`, `social_policearmy`
- người hiến: `donations_new`, `donations_regular`, `donations_irregular`

Mức khớp giữa các cột *(tự tính)*:
- Mỗi cách chia cộng lại bằng `daily` ở **100%** số dòng, trừ nhóm máu (99,87%, lệch tối đa 4 lượt).
- Tổng 13 bang = dòng "Malaysia" ở 100% số ngày. File data.gov.my và file GitHub khớp nhau ở 99,92% số ngày chung.
- **Tổng các dòng của file cơ sở chỉ khớp dòng "Malaysia" ở 90% số ngày** (lệch tối đa 155 lượt). **Đã tìm ra lý do** *(tự tính, thêm 03/12/2026)*: ngoài 22 cơ sở có tên, mỗi ngày còn **7 dòng không ghi tên cơ sở**. Các dòng này bằng 0 cho tới 12/06/2024, từ **13/06/2024** thì có số liệu, trung bình khoảng 40 lượt/ngày, 82% ở điểm hiến lưu động. Bỏ 7 dòng này thì tổng 22 cơ sở **khớp 100%** dòng "Malaysia"; phần lệch trước đó đúng bằng tổng các dòng không tên ở mọi ngày lệch.
  - Nghĩa là tổng toàn quốc và theo bang **không tính** khoảng 40 lượt/ngày này từ giữa 2024. Nguồn không nói đó là cơ sở mới chưa đặt tên hay số liệu trùng. Ai dùng file cơ sở thì phải bỏ hoặc xử lý riêng 7 dòng này.
- Mỗi cơ sở có đủ dòng cho mọi ngày; ngày không hoạt động ghi 0, không bỏ dòng. Cách ghi này giống quy tắc ở data contract của mình (tài liệu 11).

### 2.3 Các cơ sở

- **22 cơ sở.** Từ 2023, trung vị 49 lượt/ngày. Lớn nhất là **Pusat Darah Negara** (Trung tâm Máu Quốc gia) với 568 lượt/ngày, kế đến 4 bệnh viện 79–96 lượt/ngày.
- 7 cơ sở bắt đầu ghi nhận sau 2006 (muộn nhất 22/07/2019). Chuỗi của chúng **ngắn hơn và bắt đầu đột ngột**. Không cơ sở nào ngừng ghi nhận.
- Từ 2023, trung vị 4% số ngày bằng 0 mỗi cơ sở (P90 = 12%).

### 2.4 Tiểu cầu gạn tách (gần với bài toán tiểu cầu nhất)

Toàn quốc *(tự tính)*:

| Giai đoạn | TB/ngày | Ngày = 0 | % tổng lượt hiến |
|---|---|---|---|
| 2006–2019 | 9,2–13,8 | 14–17% | 0,6–1,6% |
| 2020–2026 | 16,8–18,7 | 5–8% | 1,0–1,3% |

- **Theo thứ (từ 2023):** thứ Hai–thứ Sáu 19,7–22,5; thứ Bảy 15,3; **Chủ nhật 1,1**. ACF lag 7 = 0,73 nhưng lag 1 chỉ 0,18. Đây là chuỗi do **lịch làm việc** quyết định.
- **Tập trung:** 18/22 cơ sở từng thu tiểu cầu gạn tách, nhưng Pusat Darah Negara chiếm **83%** tổng, 3 cơ sở lớn nhất chiếm 93%. Cơ sở lớn nhất từ 2023: 11,3 lượt/ngày, var/mean 2,48, 15% số ngày bằng 0 (gần như toàn Chủ nhật). Các cơ sở nhỏ chỉ 0,6–2 lượt/ngày, 36–54% số ngày bằng 0.
- **Điểm gãy 2020:** trong đợt hạn chế đi lại đầu tiên (18/03–03/05/2020), tổng lượt hiến giảm **36%** (1.012 so với 1.572/ngày cùng kỳ 2019), nhưng tiểu cầu gạn tách lại **tăng gần gấp đôi** (19,1 so với 10,2). Mức cao giữ nguyên tới 2026. Nguồn không giải thích; có thể do đổi chính sách thu gom.
- **Nhận xét:** đây là ví dụ thật về **chuỗi đổi hẳn mức** (level shift). Dùng được để thử phần giám sát drift và train lại của pipeline ([tài liệu 07](07-kien-thuc-he-thong-va-mlops.md)). Nhưng đây là số **thu gom**, không phải số bệnh viện dùng.

### 2.5 Ngày lễ và cú sốc

Ngày có tổng lượt hiến thấp nhất mỗi năm *(tự tính)*: 17/07/2015, 06/07/2016, 26/06/2017, 15/06/2018, 05/06/2019, 24/05/2020, 13/05/2021, 02/05/2022, 22/04/2023, 10/04/2024, 31/03/2025.

**Đã đối chiếu với lịch nghỉ lễ chính thức** *(thêm 03/12/2026, dùng danh sách ngày lễ Malaysia trong thư viện Python `holidays`, chạy riêng, không thêm vào repo)*: **11/11 năm** ngày thấp nhất rơi đúng **ngày nghỉ đầu tiên của Hari Raya Puasa**, riêng 2017 rơi vào ngày nghỉ thứ hai (ngày đầu 25/06/2017 là Chủ nhật). Mỗi năm chỉ có đúng một ngày đạt mức thấp nhất, kể cả các năm bằng 0, nên không phải do chọn ngày đầu trong nhiều ngày bằng nhau. Kiểm tra thêm 2006–2014 (chạy riêng, không nằm trong script): 5/9 năm ngày thấp nhất cách ngày nghỉ Hari Raya Puasa không quá 1 ngày; 2006 rơi vào Tết Nguyên đán, 2007 và 2009 vào Hari Raya Qurban, 05/05/2013 (Chủ nhật) không trùng ngày lễ nào trong danh sách.

**Nhận xét:** các ngày này trùng ngày **Hari Raya Aidilfitri** (lễ kết thúc tháng chay Ramadan). Ngày lễ này theo âm lịch Hồi giáo, mỗi năm sớm hơn khoảng 11 ngày. Tức là một model chỉ dùng "tháng" hoặc "ngày trong năm" sẽ không bắt được. Tết Nguyên Đán ở Việt Nam cũng trôi theo âm lịch, dù biên độ nhỏ hơn (trong khoảng cuối tháng 1 đến giữa tháng 2).

### 2.6 Người hiến mới

File `newdonors_state.csv` chia người hiến mới theo nhóm tuổi; các nhóm cộng khớp `total` ở 100% số ngày. Nhóm 17–24 tuổi chiếm 46%. Ít liên quan đến bài toán nhu cầu; chỉ ghi lại để biết file có gì.

---

## 3. Ghana: nhu cầu máu theo tháng của Tema General Hospital

Script: [`08_eda_ghana.py`](../../notebooks/08_eda_ghana.py). Bài báo đi kèm: tài liệu 13, mục 3.G.

### 3.1 Nguồn

- Repo GitHub `twumasiclement/TimeSeries-Forecasting`: file `Blood_data_Tema.csv` (1,9 KB) và 20 script R. **Không có file LICENSE**, GitHub không nhận ra giấy phép nào (kiểm tra lại 03/12/2026), README không nói gì về quyền dùng lại → **không có văn bản cấp phép**. README ghi dữ liệu dùng cho bài trên International Journal of Forecasting.
- Không chạy code R (đúng quy tắc). Chỉ đọc `Main_Script_IJF.r` để biết tác giả làm gì: điền thiếu bằng `na_kalman(model = "StructTS")`, tìm ngoại lai bằng `tsoutliers::tso(types = c("AO","LS","TC"))`, rồi `adf.test(k = 0)`.

### 3.2 Hình dạng và giá trị thiếu

- **93 dòng × 4 cột:** `YEAR`, `MONTH`, `QTY_DEMANDED`, `QTY_SUPPLIED`. Từ 01/2013 đến 09/2020, đủ dòng cho mọi tháng.
- **`QTY_DEMANDED`: 13 tháng thiếu (14,0%), 11 khoảng trống, trung bình 1,18 tháng/khoảng, dài nhất 3 tháng** (07–11/2016 thiếu 3 trong 5 tháng). **Khớp đúng số bài báo công bố** *(tự tính)*.
- Mọi tháng thiếu đều trước 06/2018; từ 06/2018 không thiếu tháng nào.
- **`QTY_SUPPLIED`** thiếu 9 tháng (7 khoảng). Bài báo và README **không nhắc tới cột này**.

### 3.3 Đặc điểm

| | TB | SD | Min | Max | Trung vị |
|---|---|---|---|---|---|
| Nhu cầu | 327 | 126 | 110 (06/2017) | **1.221 (03/2017)** | 323 |
| Cung | 440 | 138 | 136 (01/2013) | 961 (06/2017) | 456 |

*(tự tính, chỉ trên các tháng có số liệu)*

- Nhu cầu TB theo năm: 265 (2013) → 307 (2015–2016) → 484 (2017, do tháng 1.221) → 387 (2018) → khoảng 310 (2019–2020). Không có xu hướng tăng đều như Zenodo.
- **03/2017 = 1.221** gấp gần 4 lần trung vị, robust z = 19. Đây chắc chắn là một trong các ngoại lai bài báo sửa. **06/2017 = 110** rất thấp nhưng không vượt ngưỡng |z| > 3 của mình. Không chạy được `tsoutliers` nên chưa xác nhận đủ 3 điểm.
- **Cung > nhu cầu ở 86%** số tháng có cả hai cột; tương quan giữa hai cột 0,44. Không rõ "cung" nghĩa là gì (máu nhận từ trung tâm? máu xuất cho khoa?).
- **Hệ số tháng** (TB qua các năm): tháng 12 thấp nhất (0,78), tháng 1 = 0,88. Tháng 3 = 1,22 chủ yếu do điểm 1.221.
- **Tự tương quan rất yếu:** lag 1 = 0,25, lag 12 = 0,13 (trên chuỗi đã điền thiếu).

### 3.4 Tái lập kiểm định ADF

- Mình điền thiếu bằng Kalman smoothing (mô hình local level của `statsmodels`, gần giống `StructTS` của R) *(tự tính)*. Giá trị điền nằm trong khoảng 270–417.
- ADF với k = 0, có hằng số và xu hướng (giống `adf.test(k = 0)` của R): **−7,56** sau khi điền, **−6,41** sau khi thay thêm tháng 1.221 bằng trung vị trượt. Bài báo công bố **−4,305**. Không khớp, có thể vì cách điền thiếu và cách sửa ngoại lai khác nhau.
- Đổi sang ADF chọn số lag theo AIC và chỉ có hằng số: p = 0,038 (chỉ điền thiếu), nhưng **p = 0,20 sau khi sửa ngoại lai**, tức là không bác bỏ được "không dừng".
- **Nhận xét:** kết luận "chuỗi dừng" của bài **phụ thuộc vào cách chạy kiểm định**. Bài dựa vào tính dừng để biện minh cho backcasting. Với chỉ 93 điểm, nên báo cáo kết quả của vài cách kiểm định chứ không chỉ một con số.

### 3.5 Ý nghĩa

- Đây là **dữ liệu nhu cầu thật theo tháng duy nhất tìm được có công khai cả code**. Phù hợp làm bộ thử thứ hai cho phần dự báo theo tháng.
- Hạn chế: 93 điểm (để 12 tháng làm test thì còn 81 để train), không rõ đơn vị (túi hay đơn vị máu toàn phần), không tách chế phẩm hay nhóm máu, không có giấy phép rõ ràng.
- Tự tương quan yếu cộng với nhiễu lớn giải thích vì sao trong bài, model ML không thắng ARIMA (trừ KNN): chuỗi gần như không có cấu trúc để học.

---

## 4. Kaggle và BloodBank-AI: loại

| Nguồn | Kiểm tra ngày 03/12/2026 | Kết luận |
|---|---|---|
| Kaggle *Blood Demand Dataset* (`rishi2003das/blood-demand-dataset`) | Trang web và API đều trả **404**. Không tạo tài khoản để thử thêm | Không truy cập được; tài liệu 03 cũng đã ghi là dữ liệu giả lập |
| GitHub `JeeniaBasu/BloodBank-AI` | Repo chỉ có `README.md`, `app.py`, `train_models.py`, `requirements.txt`, `run_windows.bat`, `.gitignore`. **Không có file CSV** | README mô tả file `blood_bank_demand_shortage_2024_2026.csv` (30.480 dòng × 25 cột, 5 ngân hàng máu ở Tây Bengal, 01/2024–01/2026) nhưng file không nằm trong repo. README tự ghi: dữ liệu "không phải dữ liệu thật đã kiểm chứng". Phần phân loại tình trạng tồn kho dùng **chia ngẫu nhiên 80/20** |

Không dùng cả hai.

---

## 5. So sánh các nguồn

| | Zenodo | Malaysia | Ghana |
|---|---|---|---|
| Đo cái gì | **Nhu cầu** tiểu cầu (số cấp phát) | **Nguồn cung** (lượt hiến) | **Nhu cầu** máu (tổng) |
| Đơn vị tổ chức | 1 bệnh viện ở Nam Ninh (Trung Quốc), số từ hồ sơ trung tâm máu khu vực (sửa 04/12/2026, tài liệu 15, mục 2.1) | Toàn quốc, 13 bang, 22 cơ sở | 1 bệnh viện |
| Granularity | Ngày | Ngày | Tháng |
| Độ dài | 4 năm (1.460 ngày) | 21 năm (7.606 ngày) | 93 tháng |
| Tách theo | Cấp cứu / thường | Nhóm máu, loại hiến, địa điểm, đối tượng | Không |
| Thiếu | 1 ngày | Không (ngày 0 ghi rõ) | 14% số tháng |
| Mùa vụ chắc chắn | Tết (giảm và dời sớm); thứ yếu | Thứ rất mạnh; Hari Raya | Yếu |
| Cú sốc thật | Tháng 12/2019 | COVID-19 (2020), tiểu cầu đổi mức | Ngoại lai 03/2017 |
| Giấy phép | CC BY 4.0 | CC BY 4.0 (file data.gov.my); file GitHub không có giấy phép | Không ghi |

---

## 6. Liên quan đến quyết định "theo tháng hay theo ngày"

Handoff ghi đây là quyết định của nhóm (ghi chú phỏng vấn chọn tháng, repo đang làm theo ngày/chu kỳ). Phần này chỉ đưa bằng chứng từ dữ liệu công khai, **không đề xuất hướng nào**.

- **Dữ liệu tháng công khai rất ngắn và bẩn:** Ghana có 93 điểm, 14% thiếu, tự tương quan yếu, kết luận về tính dừng đổi theo cách kiểm định. Bài Iran (tài liệu 13, mục 3.F) có 96 tháng. Với chừng ấy điểm, các so sánh model có rất ít điểm test (12 tháng).
- **Gộp làm mất hiệu ứng mà ngày mới thấy:** ở Zenodo, Tết làm giảm sâu trong vài ngày nhưng phần lớn được bù bằng đợt tăng trước đó (mục 1.7). Theo tháng thì chỉ còn thấy tháng 2 thấp 0,74–0,96 tùy năm. Ngược lại, mùa vụ theo tháng ở Zenodo lại không lặp lại (mục 1.6), nên dữ liệu ngày không cho thêm thông tin "theo tháng" nào đáng kể.
- **Gộp làm chuỗi dễ dự báo hơn:** CV giảm từ 0,28 (ngày) xuống 0,18 (tổng 7 ngày) ở Zenodo (mục 1.9). Bài NHS Anh (tài liệu 13, mục 3.H) đạt sai số khoảng 3% nhờ gộp khối 4 tuần ở quy mô quốc gia.
- **Malaysia có cả hai:** 21 năm theo ngày, gộp ra được hơn 250 tháng. Đây là nguồn duy nhất đủ dài để so trực tiếp dự báo theo ngày rồi cộng lại với dự báo thẳng theo tháng trên cùng một chuỗi. Nhưng đó là số hiến, không phải số dùng.

---

## 7. Chưa chắc chắn

- ~~Giấy phép file Malaysia theo cơ sở và Ghana~~ → đã kiểm tra: **không có văn bản cấp phép** (mục 2.1 và 3). Muốn dùng trong báo cáo thì phải hỏi chủ dữ liệu.
- Ý nghĩa cột `QTY_SUPPLIED` (Ghana). (Lý do Malaysia lệch 10% số ngày đã tìm ra, xem mục 2.)
- ~~Đối chiếu Hari Raya với lịch nghỉ chính thức~~ → đã đối chiếu, 11/11 năm khớp (mục 2). Lịch lấy từ thư viện `holidays`, chưa so với công báo của chính phủ Malaysia.
- Không xác nhận được 3 ngoại lai mà bài Ghana đã sửa, và không tái lập được ADF −4,305.
- ~~Điểm gãy 06/2018 ở Zenodo~~ → đã kiểm định sup-F, p ≈ 0,86: không có bằng chứng điểm gãy (mục 1).
- Lý do tháng 7/2016 của Zenodo thấp bất thường (0,58) chưa rõ.
