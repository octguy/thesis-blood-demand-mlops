# Hướng dẫn xin quyền dùng MIMIC-IV

> Mục đích: có **dữ liệu truyền máu thật** làm phương án dự phòng nếu bệnh viện chưa cấp dữ liệu kịp (xem [03 — mục 3.5, 3.6](03-huong-giai-quyet-du-bao-nhu-cau-mau.md)).
> Thông tin kiểm tra trên trang PhysioNet ngày 29/11/2026: phiên bản mới nhất là **MIMIC-IV v3.1** (phát hành 10/2024).
> **Mỗi thành viên phải tự xin quyền riêng.** Bắt đầu ngay hôm nay vì phải chờ duyệt.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–04 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| `d_items` | | Bảng "từ điển" của MIMIC-IV: mỗi `itemid` ứng với tên gì (ví dụ "Platelets") |
| `inputevents` | | Bảng trong MIMIC-IV ghi mọi thứ được truyền vào bệnh nhân ICU (dịch, thuốc, máu), có thời gian và lượng |
| itemid | | Mã số của một loại vật phẩm / thao tác trong MIMIC-IV |

### Học thuật và tài liệu tham khảo
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Affiliation | | Đơn vị mình đăng ký trực thuộc khi học CITI. Với MIMIC chọn "Massachusetts Institute of Technology Affiliates" để học miễn phí |
| Completion report | | Bản báo cáo kết quả học CITI (liệt kê từng bài và điểm). PhysioNet yêu cầu file này, **không phải** certificate (giấy chứng nhận) |
| Credentialing / Credentialed user | | Quá trình PhysioNet xác minh người dùng / người dùng đã được PhysioNet xác minh danh tính và mục đích nghiên cứu, mới được tải dữ liệu hạn chế như MIMIC |
| DUA | Data Use Agreement | Thỏa thuận sử dụng dữ liệu: cam kết không chia sẻ dữ liệu, không tìm cách nhận diện bệnh nhân |
| Reference | | Người xác nhận cho đơn đăng ký (với sinh viên thường là giảng viên hướng dẫn). PhysioNet có thể gửi email hỏi người này |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| GB | Gigabyte | Đơn vị dung lượng, 1 GB = 1.000 MB |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| BigQuery | Dịch vụ cơ sở dữ liệu của Google Cloud. MIMIC-IV có sẵn trên đó: chạy câu SQL ngay trên web, không cần tải cả bộ dữ liệu về |
| SQL | Ngôn ngữ truy vấn dữ liệu trong cơ sở dữ liệu |
| wget | Lệnh tải file qua mạng trên terminal, dùng để tải dữ liệu từ PhysioNet |

---

## Tổng quan: 4 bước, khoảng 1–2 tuần

| Bước | Việc | Thời gian ước tính |
|---|---|---|
| 1 | Tạo tài khoản PhysioNet | 5 phút |
| 2 | Học khóa CITI, lấy completion report | Khoảng 3–5 giờ học (làm trong 1 buổi được) |
| 3 | Nộp đơn credentialing trên PhysioNet | 15 phút điền, **chờ duyệt vài ngày đến khoảng 2 tuần** |
| 4 | Nộp CITI report cho MIMIC-IV, ký DUA, tải dữ liệu | 15 phút sau khi được duyệt |

> Thời gian chờ duyệt là ước tính theo kinh nghiệm chung, trang PhysioNet không ghi cụ thể. Làm bước 2 và 3 càng sớm càng tốt.

---

## Bước 1 — Tạo tài khoản PhysioNet

1. Vào [physionet.org/register](https://physionet.org/register/).
2. Dùng **email trường** (`@gm.uit.edu.vn`) nếu được: hồ sơ dùng email trường dễ được duyệt hơn email cá nhân.
3. Xác nhận email.

## Bước 2 — Học khóa CITI (miễn phí)

Theo [hướng dẫn của PhysioNet](https://physionet.org/about/citi-course/):

1. Vào [citiprogram.org](https://www.citiprogram.org/), tạo tài khoản.
2. **Không** đăng ký dạng "Independent Learner" (sẽ mất phí).
3. Vào **My Courses** → **Add Affiliation** → tìm và chọn **Massachusetts Institute of Technology Affiliates**, đồng ý điều khoản.
4. Điền thông tin cá nhân, dùng địa chỉ của trường.
5. Bảng câu hỏi chọn khóa học:
   - Trả lời câu 1, 2, 3 theo hướng dẫn trên màn hình, chọn khóa **Data or Specimens Only Research**.
   - Câu 5: chọn **Yes** cho **Conflicts of Interest**.
6. Học và làm bài kiểm tra cho cả hai khóa: **Data or Specimens Only Research** và **Conflicts of Interest**. Bài kiểm tra cuối mỗi phần làm lại được nếu chưa đạt.
7. Học xong, lấy **completion report** (không phải certificate):
   **Records** → **Completion Record** → **View-Print-Share** → **view/print** → lưu thành PDF.

## Bước 3 — Nộp đơn credentialing

1. Đăng nhập PhysioNet → [Settings → Credentialing](https://physionet.org/settings/credentialing/) → điền đơn.
2. Đơn thường hỏi các thông tin sau (kiểm tra lại khi điền, form có thể thay đổi):
   - Thông tin cá nhân, đơn vị: *University of Information Technology, VNU-HCM*; vai trò: *Student*
   - **Reference**: điền tên và email **thầy hướng dẫn**. Nhớ **báo trước cho thầy** là có thể nhận email từ PhysioNet hỏi xác nhận.
   - **Mục đích nghiên cứu** (viết tiếng Anh, ngắn gọn, đúng sự thật). Mẫu:

     > I am an undergraduate student at the University of Information Technology (VNU-HCM), working on my thesis under the supervision of [tên thầy]. The thesis builds an MLOps system for forecasting daily blood product demand (red blood cells, platelets, plasma) in hospitals. I plan to aggregate de-identified transfusion events from MIMIC-IV into daily demand time series to develop and evaluate forecasting models. The data will be used only for this research and will not be shared.
3. Gửi đơn và chờ email duyệt.

## Bước 4 — Mở quyền MIMIC-IV và tải dữ liệu

Sau khi đã là **credentialed user**:

1. Vào [trang MIMIC-IV](https://physionet.org/content/mimiciv/), mục **Files** → chỗ *"You may submit your training here"*: nộp file completion report CITI (bước 2).
2. Ký **DUA** cho dự án MIMIC-IV.
3. Chọn một trong hai cách lấy dữ liệu:

**Cách A — BigQuery (khuyên dùng):** không phải tải cả bộ dữ liệu về máy.
- Trên trang MIMIC-IV, yêu cầu quyền truy cập BigQuery (cần tài khoản Google).
- Dữ liệu nằm trong các schema `mimiciv_v3_1_hosp` và `mimiciv_v3_1_icu`.
- Chỉ cần chạy một câu SQL đếm số lần truyền máu theo ngày, rồi tải về bảng kết quả nhỏ.

**Cách B — Tải file về máy bằng wget:**
```bash
wget -r -N -c -np --user <tên đăng nhập PhysioNet> --ask-password https://physionet.org/files/mimiciv/3.1/
```
Bộ dữ liệu nặng nhiều GB. Đề tài chỉ cần 2 file trong thư mục `icu/`: `inputevents.csv.gz` và `d_items.csv.gz`. Lưu vào `data/raw/mimiciv/` (thư mục này không được commit).

---

## Sau khi có dữ liệu: lấy nhu cầu máu theo ngày

Ý tưởng: lọc các lần truyền chế phẩm máu trong `inputevents`, rồi đếm theo ngày và theo loại chế phẩm.

1. Tìm `itemid` của chế phẩm máu trong `d_items` (tìm các tên chứa "Red Blood Cells", "Platelets", "Plasma", "Cryoprecipitate"). Theo các nghiên cứu trước, mã thường gặp là:

   | itemid | Chế phẩm |
   |---|---|
   | 225168 | Packed Red Blood Cells (hồng cầu) |
   | 225170 | Platelets (tiểu cầu) |
   | 220970 | Fresh Frozen Plasma (huyết tương) |
   | 225171 | Cryoprecipitate (tủa lạnh) |

   > Các mã này cần **kiểm tra lại trong `d_items`** của bản v3.1 trước khi dùng.
2. Chỉ giữ dòng có lượng truyền dương, lấy ngày từ cột `starttime`.
3. Đếm số lần truyền mỗi ngày cho từng chế phẩm → chuỗi thời gian nhu cầu theo ngày.

Hạn chế cần ghi trong báo cáo:
- Chỉ có bệnh nhân **ICU** của một bệnh viện ở Mỹ (Beth Israel Deaconess, Boston), không phải toàn viện.
- **Ngày tháng bị dịch** đi nhiều năm để ẩn danh: dùng được thứ trong tuần và mùa trong năm tương đối, nhưng không khớp ngày lễ thật.
- Không có tồn kho và số đơn vị hủy, nên mô phỏng tồn kho phải dùng giả định.

---

## ⚠️ Quy định bắt buộc khi đã có dữ liệu

- **Không chia sẻ dữ liệu cho bất kỳ ai** chưa có quyền, kể cả bạn cùng nhóm nếu người đó chưa được duyệt.
- **Không commit dữ liệu lên GitHub.** `data/` đã được `.gitignore` chặn, nhưng vẫn kiểm tra `git status` trước khi commit.
- **Không đưa dữ liệu dạng từng dòng vào các dịch vụ AI trực tuyến** (ChatGPT, Claude...). PhysioNet có hướng dẫn riêng về việc này, đọc kỹ DUA khi ký. Chỉ chia sẻ **kết quả đã tổng hợp theo ngày** hoặc code.
- Trích dẫn MIMIC-IV đúng cách theo phần "Citation" trên trang dữ liệu.
