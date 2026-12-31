# Kết quả: bốn mức tự động hóa trên tiểu cầu, xe buýt, tàu và điện

Chạy ngày 31/12/2026 theo [dac-ta-vong-doi.md](dac-ta-vong-doi.md), mục 3, bằng chính vòng lặp hằng đêm. Bảng đầy đủ ở `reports/thesis_study/config_driven/`. Pinball: càng thấp càng tốt.
"Rõ" cần khoảng 95 % không chứa 0 và p Holm dưới 0,05. Không rõ không có nghĩa là như nhau. Dữ liệu nào cũng đã được xem trong các nghiên cứu trước.

## Tiểu cầu, 2018 và 2019 (14 phép chính)

- **Không bước nào tốt hơn rõ** ở bất kỳ tầm nào. Chiều quan sát được phần lớn là bất lợi: 11 trong 12 phép so giữa các mức nghiêng về phía mức cao hơn kém hơn, tuy chỉ một phép là rõ.

| Mức giảm pinball, túi mỗi ngày (số âm: mức cao hơn kém hơn) | Ngày mai | Kỳ 7 ngày | Kỳ 30 ngày |
|---|---:|---:|---:|
| S2 so với S1 | 0,006 [−0,047; 0,065] | −0,000 [−0,047; 0,047] | −0,132 [−0,239; −0,047], p Holm 0,10 |
| B so với S2 | −0,002 [−0,006; 0,002] | −0,011 [−0,025; 0,003] | −0,020 [−0,086; 0,058] |
| C so với B | −0,041 [−0,103; 0,028] | −0,085 [−0,199; 0,015] | −0,014 [−0,035; 0,001] |
| C so với S1 | −0,036 [−0,124; 0,066] | −0,096 [−0,196; 0,000], p Holm 0,60 | **−0,167 [−0,264; −0,088], p Holm 0,008** |
| Mô hình riêng (S2) so với trung bình cùng thứ | – | 0,491 [0,168; 0,858], p Holm 0,07 | 0,102 [−0,278; 0,495] |

- **Kém hơn rõ: mức C so với S1 ở kỳ 30 ngày**, 0,167 túi mỗi ngày [0,089; 0,264], khoảng 7 %, p Holm 0,008. Phần lớn đến từ bước chỉnh khoảng (0,132 túi, riêng bước này chưa rõ sau hiệu chỉnh).
- Độ phủ ngày mai của S2 gần 80 % hơn S1: 77,3 % lên 80,0 % (2018), 72,3 % lên 79,7 % (2019). Mức gần thêm trung bình là 5,1 điểm phần trăm [−0,6; 6,6], khoảng này chứa 0.
- Kỳ 30 ngày của năm 2019: khoảng 80 % chỉ chứa 67–69 % số kỳ ở cả bốn mức. Chỉnh khoảng không sửa được điều này. Tầm này chỉ có khoảng 12 khối, nên kết luận chỉ nói về hai năm đã chấm.
- Mô hình riêng so với trung bình cùng thứ: kỳ 7 ngày sai ít hơn 0,49 túi mỗi ngày [0,17; 0,86] nhưng p Holm 0,07; kỳ 30 ngày chưa đủ bằng chứng.
- Ở mức B, trong hai năm cổng nhận 1 trên 8 bản cập nhật theo lịch của ngày mai, 3 trên 8 của kỳ 7 ngày và 4 trên 8 của kỳ 30 ngày.
- **Có lẽ Tết bị nhầm là thay đổi.** Tín hiệu đầu tiên của cả hai năm đến ngay sau Tết: 26/02/2018 (Tết 15–21/02) và 12/02/2019 (Tết 4–10/02), và cả hai lần dẫn đến thay mô hình. Đây là suy luận từ thời điểm, chưa được kiểm tra riêng.
- **Quyết định tự động đúng khoảng một nửa**: 10 trên 21 lần ở mức B và C, phương án được chọn tốt hơn phương án bị bỏ trong 28 ngày sau đó; riêng mức C là 7 trên 15.
- Hệ thống dừng để hỏi người 2 lần trong năm 2018 và 4 lần trong năm 2019.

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

- **C tốt hơn rõ B** trên xe buýt (21 %) và tàu (20 %). Toàn bộ mức giảm nằm ở 2020–2022; trong 2018–2019 C không thấp hơn B trên chuỗi nào trong hai chuỗi này.
- **C so với người chọn lại mỗi năm:** hơn rõ trên tàu; trên xe buýt chưa rõ (p Holm 0,07). **So với mỗi quý:** C có pinball cao hơn trên cả hai chuỗi giao thông: xe buýt 0,082 điểm [0,023; 0,153], p Holm 0,10; tàu 0,026 điểm [−0,034; 0,084]. Chưa phép nào rõ.
- **So với trung bình bốn tuần cùng thứ:** chưa đủ bằng chứng trên hai chuỗi giao thông cho cả năm năm. Riêng 2020–2022, cách đơn giản sai ít hơn C (xe buýt 1,72 so với 1,98; tàu 1,64 so với 2,22).
- **Điện:** C và B gần như trùng nhau, và mức C không thay mô hình ngày mai lần nào. C hơn rõ cách đơn giản, nhưng chưa phân biệt được với B hay hai cách do người chọn lại.
- **Kỳ 7 và 30 ngày, chỉ mô tả: thích nghi không giúp ích.** Trên cả ba chuỗi và cả hai tầm, C không thấp hơn S1, tức mô hình cố định. C sai nhiều hơn B ở kỳ 7 ngày của tàu và ở cả hai kỳ của điện. Riêng 2020–2022, trung bình bốn tuần cùng thứ sai ít hơn C ở cả hai kỳ trên hai chuỗi giao thông.
- Quyết định thay mô hình trên hai chuỗi giao thông: 13 trên 16 lần tốt hơn giữ mô hình cũ trong 28 ngày sau đó. Ba lần sai đều sai nhiều: kém hơn 18 %, 44 % và 48 %.

### Thích nghi nhanh đến đâu

Nhu cầu xe buýt giảm khoảng 70 % từ tháng 2 đến tháng 4/2020, tàu khoảng 87 %. Tính từ 16/03/2020, mức C trên cả hai chuỗi:

| Mốc | Số ngày |
|---|---:|
| Tín hiệu đầu tiên dẫn đến hành động (04/05) | 49 |
| Thay mô hình lần đầu (29/06) | 105 |
| Sai số hết cao theo mức lúc khởi động | 872 với xe buýt, chưa đến hết 2022 với tàu |

Đo theo cách khác, thêm sau khi thấy điểm: sau bao nhiêu ngày thì pinball bảy ngày thấp bằng mức trung bình 2018–2019 của chính cách đó (`changed_first_weeks.csv`)?

| | Xe buýt | Tàu |
|---|---:|---:|
| S1 và S2 | chưa đến hết 2022 | chưa đến hết 2022 |
| B, chỉ học theo lịch | 565 | chưa đến hết 2022 |
| **C** | **202** | **209** |
| Người chọn lại mỗi năm | 344 | 600 |
| Người chọn lại mỗi quý | 140 | 297 |
| Trung bình bốn tuần cùng thứ | 35 | 35 |

- S2 và B không trở lại mức sai số bình thường đến hết 2022 trên cả hai chuỗi.
- Với điện, mức nhu cầu giảm ít hơn. Sai số của cả S2, B và C vượt mức cao ở ngày 28 và hết cao ở ngày 29 tính từ 23/03/2020, trước khi có tín hiệu nào dẫn đến hành động (ngày 77 ở mức C).
- Bản cập nhật ngày 21/03 là do lịch 90 ngày tình cờ rơi vào đó, không phải do hệ thống phát hiện. Cột "first action by a signal" được thêm sau khi thấy điểm để tách hai việc này. Bản này còn làm hệ thống phải chờ: cổng chỉ so được khi bản đang dùng đủ 42 ngày tuổi, tức 02/05, và lần xem kế tiếp là 04/05.
- Tín hiệu nhanh nhất chỉ nhìn phía vượt cận trên. Khi nhu cầu sụt, hệ thống phải đợi hai tín hiệu xem mỗi tuần.
- Trong lúc chờ, chỉnh khoảng có tác dụng ngay: 16/03–30/04, khoảng dự báo của C chứa đúng 65 % và 67 % số ngày, còn S1 chỉ 17 % và 22 %. S2 cho đúng con số của C, nên đây là công của bước chỉnh khoảng. Cả hai vẫn dưới mục tiêu 80 %.
- Có lẽ mức nền 90 ngày làm hệ thống chậm khi nhu cầu sụt đột ngột; các lượt chạy này chưa kiểm tra riêng điều đó.
- "Sai số cao" so theo tỷ lệ của mức nhu cầu. Khi nhu cầu chỉ còn một phần, cùng một sai số túi thành tỷ lệ lớn hơn, nên mốc cuối cùng nghiêm khắc hơn cảm nhận của người dùng.

### Việc để lại cho người

- **Cảnh báo gần như lúc nào cũng mở**: 92–98 % số đêm trên ba chuỗi này, 54–81 % trên tiểu cầu. Vì vậy thước đo "cảnh báo đầu tiên" không có ý nghĩa: đã có cảnh báo mở sẵn. Người trực khó coi trọng một cảnh báo luôn sáng.
- Kiểm tra số liệu hỏi lại 28 lần trên chuỗi tàu, 2 lần trên xe buýt và không lần nào trên điện. Tất cả đều là số thật; 26 trong 28 lần của tàu rơi vào đợt sụt từ tháng 3 đến tháng 6/2020.
- Trên 24 năm giả lập không có thay đổi: trung bình 2,5 tín hiệu dẫn đến hành động mỗi năm. 18 trên 24 năm có ít nhất một lần thay mô hình không cần thiết ở một trong ba tầm, trung bình 1,8 lần mỗi năm; riêng ngày mai là 11 trên 24 năm, 0,5 lần mỗi năm. Các năm này không có ngày lễ và thời tiết, nên thực tế có thể nhiều hơn.

## Kiểm chứng

- Chương trình độc lập tính lại từ số liệu gốc: 23 trên 24 phép đạt ở cả tám lượt tiểu cầu. Phép còn lại không đạt vì các lượt này không bật lưu trace; bỏ riêng câu hỏi về trace thì phép đó đạt ở cả tám lượt (`*-khong-hoi-trace.txt`, cùng thư mục kiểm chứng).
- Ba chuỗi ngoài y tế: S2 trùng khít bản tính riêng sau 56 ngày đầu; trước đó lệch tối đa 0,04 vì cách khởi động khoảng khác nhau. Chương trình độc lập đã tính lại bốn lượt B và C của xe buýt và tàu, mỗi lượt 1.826 đêm: 22 phép đạt, không phép nào không đạt, 2 phép bỏ qua vì chế độ chạy một phiên không lưu nhật ký từng đêm và hồ sơ MLflow. Các lượt còn lại đang được tính.
