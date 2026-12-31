# Dữ liệu dùng trong các thí nghiệm

Tải và kiểm tra bằng một lệnh: `python tools/fetch_public_data.py du-lieu`. Lệnh này so mã SHA-256 của từng tệp với tệp khóa luận đã dùng và dừng lại nếu khác.

| Tên | Là gì | Nguồn và giấy phép | Số ngày dùng | Dùng ở đâu |
|---|---|---|---:|---|
| **Tiểu cầu** | Số túi tiểu cầu cấp mỗi ngày (cấp cứu + thường) của một bệnh viện ở Nam Ninh, Trung Quốc, kèm thời tiết | [Zenodo 14651033](https://zenodo.org/records/14651033), CC BY 4.0 | 1.460 ngày, 01/01/2016–31/12/2019 | Mọi kết quả chính |
| **Xe buýt, tàu** | Lượt đi xe buýt và tàu mỗi ngày của Chicago | [Chicago Data Portal 6iiy-9s97](https://data.cityofchicago.org/d/6iiy-9s97), điều khoản sử dụng của cổng dữ liệu | 3.652 ngày, 2013–2022 | Khi quy luật thay đổi |
| **Điện** | Nhu cầu điện mỗi nửa giờ của nước Anh, cộng thành ngày | [NESO, Historic Demand Data](https://www.neso.energy/data-portal/historic-demand-data), NESO Open Data Licence | 3.652 ngày, 2013–2022 | Khi quy luật thay đổi |
| **Hồng cầu** | Số túi hồng cầu cấp mỗi ngày của bệnh viện trong đề tài | Nội bộ, **không công bố** | – | Chỉ nêu kết luận bằng lời |

## Những điều cần biết về từng bộ

**Tiểu cầu**
- Tệp gốc **không có cột ngày**. Ngày được dựng lại từ cột thứ, tháng và năm. Tên cột thứ trong tệp bị lệch một ngày: cột "Monday" thật ra là Chủ nhật. Cách dựng ở hàm `load_zenodo_platelet`, tệp [src/bloodcast/sources.py](../src/bloodcast/sources.py).
- **Ngày 01/03/2019 không có dòng nào.** Khi chạy, hệ thống dừng và hỏi; câu trả lời "chưa biết" được ghi sẵn. Ngày này không được chấm điểm và không được dùng để học.
- Nhu cầu là số túi **đã cấp**, không phải số túi khoa đã yêu cầu.

**Xe buýt, tàu, điện**
- Mỗi chuỗi được nhân với một hằng số để trung bình 2013–2016 bằng 65,33, tức trung bình tiểu cầu 2016–2018. Nhờ vậy dùng được cùng bộ thông số mô hình. Vì vậy trong tệp, số lượt đi là số lẻ quanh 65 chứ không phải hàng trăm nghìn.
- Không có thời tiết. Ngày lễ là ngày lễ liên bang Hoa Kỳ hoặc bank holiday của Anh và xứ Wales, viết trong [tools/run_changed_pattern_study.py](../tools/run_changed_pattern_study.py).
- Cổng Chicago thêm số mới mỗi tháng, nên tệp tải hôm nay dài hơn tệp của khóa luận. Lệnh tải chỉ so các ngày 2013–2022.

**Bản đã xử lý** của bốn chuỗi công khai nằm ở [levels/series/](levels/series/), mỗi tệp hai cột `date,demand`. Nếu một ngày nào đó nguồn gốc không còn, vẫn tính lại được mọi điểm số từ đây.

**Dữ liệu bệnh viện** không bao giờ nằm trong repo này, kể cả dự báo, biểu đồ hay cấu hình. Người có quyền truy cập dùng `tools/run_levels.py prepare ... --source private`; chương trình từ chối ghi kết quả ra ngoài `data/private_reports/`.
