# Kết quả: bốn mức tự động hóa trên tiểu cầu, xe buýt, tàu và điện

Chạy ngày 31/12/2026 theo [dac-ta-vong-doi.md](dac-ta-vong-doi.md), mục 3, bằng chính vòng lặp hằng đêm. Bảng đầy đủ ở `reports/thesis_study/config_driven/`. Pinball: càng thấp càng tốt.
"Rõ" cần khoảng 95 % không chứa 0 và p Holm dưới 0,05. Không rõ không có nghĩa là như nhau. Dữ liệu nào cũng đã được xem trong các nghiên cứu trước.

## Tiểu cầu, 2018 và 2019 (14 phép chính)

- **Không bước nào tốt hơn rõ** ở bất kỳ tầm nào.
- **Kém hơn rõ: mức C so với S1 ở kỳ 30 ngày**, 0,167 túi mỗi ngày [0,089; 0,264], khoảng 7 %, p Holm 0,008. Phần lớn đến từ bước chỉnh khoảng (0,132 túi, riêng bước này chưa rõ sau hiệu chỉnh).
- Ngày mai, C so với B: kém 0,041 túi [−0,028; 0,103], chưa đủ bằng chứng.
- Độ phủ ngày mai của S2 gần 80 % hơn S1: 77,3 % lên 80,0 % (2018), 72,3 % lên 79,7 % (2019). Khoảng 95 % của mức gần thêm chứa 0.
- Mô hình riêng so với trung bình cùng thứ: kỳ 7 ngày sai ít hơn 0,49 túi mỗi ngày [0,17; 0,86] nhưng p Holm 0,07; kỳ 30 ngày chưa đủ bằng chứng.
- Cổng từ chối phần lớn bản cập nhật theo lịch: ở mức B, ngày mai chỉ nhận 1 trên 8 bản trong hai năm.
- **Tết bị nhầm là thay đổi.** Tín hiệu đầu tiên của cả hai năm đến ngay sau Tết: 26/02/2018 (Tết 15–21/02) và 12/02/2019 (Tết 4–10/02), và cả hai lần dẫn đến thay mô hình.
- **Quyết định tự động đúng khoảng một nửa**: 10 trên 20 lần, phương án được chọn tốt hơn phương án bị bỏ trong 28 ngày sau đó.

## Xe buýt, tàu và điện, 2018–2022 (12 phép chính, thăm dò)

Pinball ngày mai, phần trăm của mức nhu cầu 2013–2016:

| | Xe buýt | Tàu | Điện |
|---|---:|---:|---:|
| S1, không thích nghi | 3,23 | 3,79 | 0,92 |
| S2 | 2,80 | 3,01 | 0,91 |
| B | 2,34 | 2,57 | 0,89 |
| **C** | **1,85** | **2,05** | **0,89** |
| Người chọn lại mô hình mỗi năm, chỉnh khoảng mỗi đêm | 2,03 | 2,30 | 0,89 |
| Người chọn lại mỗi quý, chỉnh khoảng mỗi đêm | 1,76 | 2,02 | 0,90 |
| Trung bình bốn tuần cùng thứ | 2,16 | 2,24 | 1,67 |

- **C tốt hơn rõ B** trên xe buýt (21 %) và tàu (20 %). Toàn bộ mức giảm nằm ở 2020–2022; trong 2018–2019 không có khác biệt đáng kể.
- **C so với người chọn lại mỗi năm:** hơn rõ trên tàu; trên xe buýt chưa rõ (p Holm 0,07). **So với mỗi quý:** không hơn trên chuỗi nào ở hai chuỗi giao thông; trên xe buýt người còn nhỉnh hơn.
- **So với trung bình bốn tuần cùng thứ:** chưa đủ bằng chứng trên hai chuỗi giao thông cho cả năm năm. Riêng 2020–2022, cách đơn giản sai ít hơn C (xe buýt 1,72 so với 1,98; tàu 1,64 so với 2,22).
- **Điện:** C và B gần như trùng nhau. Cả hai hơn rõ cách đơn giản.
- Kỳ 7 và 30 ngày, chỉ mô tả: C không cho thấy lợi ích ổn định; trên tàu, kỳ 7 ngày, C sai nhiều hơn B.
- Quyết định thay mô hình trên hai chuỗi giao thông: 13 trên 16 lần tốt hơn giữ mô hình cũ.

### Thích nghi nhanh đến đâu

Nhu cầu xe buýt giảm khoảng 70 % từ tháng 2 đến tháng 4/2020, tàu khoảng 87 %. Tính từ 16/03/2020, mức C trên cả hai chuỗi:

| Mốc | Số ngày |
|---|---:|
| Tín hiệu đầu tiên dẫn đến hành động (04/05) | 49 |
| Thay mô hình lần đầu (29/06) | 105 |
| Sai số hết cao theo mức lúc khởi động | 872 với xe buýt, chưa đến hết 2022 với tàu |

- Bản cập nhật ngày 21/03 là do lịch 90 ngày tình cờ rơi vào đó, không phải do hệ thống phát hiện. Cột "first action by a signal" được thêm sau khi thấy điểm để tách hai việc này.
- Trong lúc chờ, chỉnh khoảng có tác dụng ngay: 16/03–30/04, khoảng dự báo của C chứa đúng 65 % và 67 % số ngày, còn S1 chỉ 17 % và 22 %.
- Trung bình bốn tuần cùng thứ hồi phục nhanh hơn: khoảng năm đến sáu tuần. Mức nền 90 ngày, hữu ích khi nhu cầu đổi chậm, lại làm hệ thống chậm khi nhu cầu sụt đột ngột.
- "Sai số cao" so theo tỷ lệ của mức nhu cầu. Khi nhu cầu chỉ còn một phần, cùng một sai số túi thành tỷ lệ lớn hơn, nên mốc cuối cùng nghiêm khắc hơn cảm nhận của người dùng.

### Việc để lại cho người

- **Cảnh báo gần như lúc nào cũng mở**: 92–98 % số đêm trên ba chuỗi này, 54–81 % trên tiểu cầu. Vì vậy thước đo "cảnh báo đầu tiên" không có ý nghĩa: đã có cảnh báo mở sẵn. Người trực khó coi trọng một cảnh báo luôn sáng.
- Kiểm tra số liệu hỏi lại 28 lần trên chuỗi tàu, đều là số thật khi nhu cầu sụt.
- Trên 24 năm giả lập không có thay đổi: trung bình 2,5 tín hiệu mỗi năm, và 18 trên 24 năm có ít nhất một lần thay mô hình không cần thiết ở một trong ba tầm.

## Kiểm chứng

- Chương trình độc lập tính lại từ số liệu gốc: 23 trên 24 phép đạt ở cả tám lượt tiểu cầu. Phép còn lại không đạt vì các lượt này không bật lưu trace; bỏ riêng câu hỏi về trace thì phép đó đạt.
- Ba chuỗi ngoài y tế: S2 trùng khít bản tính riêng sau 56 ngày đầu; trước đó lệch tối đa 0,04 vì cách khởi động khoảng khác nhau. Chương trình độc lập chưa đọc được ba chuỗi này.
