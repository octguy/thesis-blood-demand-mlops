# Báo cáo tiến độ 26/12 – 28/12/2026

Báo cáo này chỉ ghi phần **khác** so với [báo cáo 24/12 – 26/12](2026-12-26-bao-cao-tien-do.md). Riêng Mục 2 gom lại kết quả của từng phần trong MLOps để có thể đọc riêng. Những chỗ ghi **không đổi** nhắc lại kết quả cũ.

**Kết luận chung.** Trên chuỗi tiểu cầu này, nhóm vẫn khuyên dùng S1, tức giữ mô hình và kiểm tra số liệu tự động mỗi đêm. Bản trình diễn trên AWS chạy cách C. Chưa thấy dự báo của C chính xác hơn S1 một cách rõ ràng.

- **Huấn luyện lại có ích hay không còn tùy chuỗi.** Trên tiểu cầu, ngay cả mô hình không học lại vẫn theo được một phần thay đổi của nhu cầu nhờ trung bình trượt. Trên hồng cầu ở bệnh viện, huấn luyện lại giúp giảm sai số rõ ràng.
- **Kiểm tra số liệu có ích nhưng vẫn để lọt lỗi.** Trong 20 tệp nhóm sửa để thử, có 2 tệp sai vẫn được nhận. Đã sửa một trường hợp. Tráo tên hai cột mà tổng vẫn đúng thì chưa bắt được.
- **Có thể tìm lại căn cứ của từng dự báo.** Trong phép thử với tác nhân phần mềm, hai bên cùng đúng 14/15 câu. Bên chỉ dùng tệp của cách đơn giản mất ít thời gian hơn.

<!-- reports/thesis_study/robustness/stars/comparisons.csv, o3_tracing.csv. G8: reports/thesis_study/gaps/C/G8_files.csv. Khuyến nghị: report/generated/nc-ra-soat-tung-phan.tex. AWS: infra/ecs/README.md và README.md. -->

## 1. Thay đổi về kết luận

| Vấn đề | Báo cáo trước | Hiện nay | Vì sao đổi |
|---|---|---|---|
| Huấn luyện lại | Chưa thấy lợi ích rõ ràng | Chỉ nên kết luận như vậy cho chuỗi tiểu cầu có mức nền cập nhật mỗi đêm | Thử bỏ mức nền và đối chiếu riêng trên hồng cầu |
| Lỗi phần mềm | Chưa thử | Trong 24 lỗi cài vào, 23 lỗi bị phát hiện trước khi đưa bản mới lên, một lỗi đến đêm chạy mới bị chặn | Đã thử trên bản sao của một đợt phát hành |
| Quay về mô hình trước | Chưa chạy được với B và C | Đã sửa, đã thử với C | Có thể lấy lại bản trước nếu còn hồ sơ và tệp mô hình |
| Khi một đêm bị ngắt | Cả năm cách đều thiếu dự báo | Có thể chạy lại cùng đêm sau khi nhả khóa và đợi đủ thời gian | Đã sửa và thử trên bản sao |
| Bản trình diễn | Vẫn theo quy tắc cũ | Dùng C, khởi đầu bằng hồi quy phân vị tuyến tính | Đổi cấu hình ngày 27/12, sau khi đã biết kết quả năm 2019 |

<!-- reports/thesis_study/robustness/t8_faults.csv, o2_drill2_fixed.csv. report/bao-cao.tex, mục 3.2, 3.8.4 và bảng 4.1. -->

## 2. MLOps có ích ở phần nào?

| Phần đã thử | Kết luận | Điều kiện hoặc giới hạn |
|---|---|---|
| Kiểm tra số liệu mỗi đêm | **Có ích** | So với người kiểm tra hằng tuần, nếu có người sửa ngay trong tối |
| Hiệu chỉnh khoảng | **Có ích** cho độ phủ năm 2019 | **Không** đạt tiêu chí khuyên dùng khi gộp 2017 và 2018 |
| Huấn luyện lại theo lịch | **Chưa đủ bằng chứng** trên tiểu cầu | Lợi ích giảm khi đã có mức nền cập nhật mỗi đêm |
| Cảnh báo, so bảy mô hình rồi đổi | **Chưa đủ bằng chứng** | Phần lợi năm 2018 tập trung vào một đợt |
| Cổng chặn và chạy song song (shadow) | **Có ích** trong phép thử đưa lỗi vào | Vẫn lọt bản hỏng, nhất là khi sai lệch nhỏ |
| Quay về bản trước, chạy lại, khôi phục | **Có ích** trong diễn tập | Chưa đo thời gian khôi phục trên AWS |
| Lưu căn cứ từng đêm | **Có ích** cho truy vết | Chưa thấy giúp trả lời đúng nhiều câu hơn |
| Bớt việc cho người | **Có ích** khi ít lỗi | Chưa đo số giờ làm việc thực tế |
| Tiết kiệm thời gian máy | **Không** | C tốn hơn cả A và S1 |
| Chọn C thay S1 vì dự báo chính xác hơn | **Chưa đủ bằng chứng** | Chưa có năm mới để kiểm tra |

**Cách đọc.** Dữ liệu tiểu cầu lấy từ Zenodo 14651033. Nhóm gọi một “unit” là một túi. Năm 2017 dùng chọn biến và thông số, năm 2018 chọn mô hình khởi đầu và cách vận hành. Nhóm đã xem cả năm 2019 trước khi khóa giao thức chạy lại. Hồng cầu ở bệnh viện được xét riêng.

**[Năm cách vận hành, không đổi](2026-12-26-bao-cao-tien-do.md).** A học một lần, giả định có người kiểm tra mỗi thứ Hai. S1 kiểm tra tự động mỗi đêm. S2 thêm chỉnh khoảng. B thêm học lại mỗi 90 ngày. C thêm cảnh báo, so bảy mô hình, chạy song song rồi xét đổi.

**Quy ước.** Pinball là điểm phạt dự báo, tính bằng túi, thấp hơn là tốt hơn. Khi so hai cách, **số dương nghĩa là cách nêu trước tốt hơn**. Số trong ngoặc vuông là khoảng tin cậy 95%. Khoảng nằm hẳn về một phía của 0 thì ghi “rõ ràng”, còn lại là “chưa phân biệt được”. Khi xét nhiều phép so chính cùng lúc, còn phải qua hiệu chỉnh Holm. Nếu không đạt thì ghi “chưa đủ bằng chứng”. Số lần xảy ra trong diễn tập chỉ là số đếm.

<!-- docs/giao-thuc-2019-v2.md, docs/giao-thuc-kiem-tra-do-ben.md. NC = reports/thesis_study, T = NC/robustness, G = NC/gaps, BC = report/generated. -->

### 2.1. Số liệu sai thì hệ thống làm gì?

- **Sửa ngay thì bớt dự báo sai (không đổi).** Với năm lỗi ở Hình 1, mỗi loại thử một lần mỗi tháng, số dự báo bị lệch từ A sang S1 giảm từ 304 xuống 90 năm 2018 và từ 228 xuống 0 năm 2019.
- **Lỗi nhỏ có thể kéo dài (không đổi).** Gõ 4 thành 40 ngày 15/02/2018 vẫn lọt. C học từ số sai nên lệch 319 dự báo. Cộng độ lệch tuyệt đối của trung vị, C lệch 91 túi, A lệch 6.125 túi.
- **Còn tùy người trực (không đổi).** Nếu A cũng kiểm tra mỗi tối thì S1 không còn lợi thế. Nếu chờ đến thứ Hai mới sửa, B và C mỗi cách thiếu 48 dự báo cho mỗi loại lỗi năm 2019.

<!-- BC/vh2018-chot-loi-so-lieu.tex, BC/vh2019-loi-so-lieu.tex, BC/vh2018-chot-loi-bang.tex, BC/vh2019-loi-bang.tex và BC/vh2019-ky-su-bang.tex. Hình 1 lấy lại từ báo cáo 26/12, mục 2.2. -->

![Ảnh hưởng của năm loại lỗi đến dự báo](../figures/bao-cao-2026-12-26/du-lieu-sai.png)

*Hình 1. Kết quả với quy tắc lúc nghiên cứu, khi có người sửa ngay trong tối.*

**Thử sửa cả tệp đầu vào (G8).** Với cùng một ngày nhận và nhật ký nhập còn trống, hệ thống đọc đúng 2 tệp, từ chối 16 tệp và nhận nhầm 2 tệp. Trong 16 lần từ chối có một lần báo sai tuần.

- **Mất chữ số cuối.** Cột D2 từ 60 thành 6, tổng từ 66 xuống 12 túi. Quy tắc cũ hỏi khi tổng bằng 0 hoặc trên 5 lần mức thường ngày nên bỏ lọt. Mức thường ngày là trung bình tối đa 90 ngày trước đó, khi có ít nhất 28 ngày. Chọn mức 5 thay cho 3 vì không hỏi nhầm ngày nào trong 1.068 ngày thật và bắt được 1.031 lần gõ thừa số 0.
- **Tráo nhãn D1 và D2.** Số cấp cứu và số thường bị đảo ở cả 902 ngày nhưng tổng vẫn đúng. Kiểm tra tổng vẫn không nhận ra.
- **Bản sửa đã gộp vào main ngày 28/12.** Hệ thống hỏi thêm khi tổng dưới 1/5 mức thường ngày. Khi thiếu trọn tuần, hệ thống yêu cầu đối chiếu với sổ có ngày thay vì đoán tuần thiếu. Nhóm dùng lại hệ số 5 theo chiều ngược lại, chưa có nghiên cứu chọn giới hạn dưới.
- **Đổi lại, phải xác nhận cả những số thấp mà đúng.** Có 9 ngày như vậy trong 2016–2019, trong đó 5 ngày thuộc 2018–2019, không có ngày nào trong tháng 12/2019. Sau khi xác nhận, cả 730 dự báo của C vẫn khớp trong sai số cho phép. Các bảng lỗi và số thao tác đã công bố dùng quy tắc cũ.

<!-- G/C/G8_files.csv, BC/nc-so-khac-thuong.tex. Commit df53b4c (#46), bảng Day/Total/Average và phần Verification trong thông điệp commit, docs/so-can-cu.md và docs/van-hanh.md tại commit đó. -->

### 2.2. Khoảng dự báo có sát mức 80% không?

- **Độ phủ gần mục tiêu hơn (không đổi).** Năm 2019, S1 đạt 72,3% [67,0; 77,7], S2 đạt 79,7% [74,2; 83,8]. Số ngày vượt mức cao giảm từ 54 xuống 39. Đổi lại, độ rộng trung bình tăng từ 36,9 lên 45,7 túi, trung vị không đổi.
- **Pinball chưa tốt hơn (không đổi).** Nhóm giữ 56 sai số gần nhất vì độ phủ của mô hình khởi đầu năm 2018 tăng từ 76,4% lên 80,3%. Tuy vậy, gộp 2017 và 2018, S2 kém S1 rõ ràng về pinball, −0,019 [−0,035; −0,003]. Riêng năm 2019 là 0,035 [−0,039; 0,177], chưa phân biệt được.
- **Độ phủ cả năm che mất những lúc khoảng quá hẹp (T9).** Trong quý đầu năm 2019, A chỉ đạt 61,8%, C đạt 79,8%. Tách riêng bước chỉnh khoảng và lấy trung bình qua bảy mô hình khởi đầu (T2), pinball giảm 0,058 [−0,030; 0,217] năm 2019, chưa rõ ràng.

<!-- BC/nc-ket-qua-do-phu.tex, BC/vh2019-chinh-sach.tex, BC/nc-chinh-khoang.tex, BC/nc-ra-soat-tung-phan.tex, BC/vh2019-chenh-lech.tex. T/t9_calibration.csv, T/T2/effects.csv. Hình 2: báo cáo 26/12, mục 4. -->

![Độ phủ hai năm theo từng cách vận hành](../figures/bao-cao-2026-12-26/do-phu.png)

*Hình 2. A và S1 có cùng độ phủ. Chỉ thêm chỉnh khoảng đã đưa độ phủ gần mục tiêu hơn.*

**Trang chỉ kể điều đã xảy ra (không đổi).** Khi thử S1 năm 2019, tỷ lệ vượt mức cao là 14,8% khi trang ghi “Cần kiểm tra thêm” và 14,9% khi ghi “Có thể tham khảo”. Nay trang ghi “Chưa có cảnh báo sai số” thay cho “Có thể tham khảo”. Chưa biết ngày mai có vượt mức cao không.

<!-- BC/vh2019-nhan-trang.tex, nhãn khi chạy nghiên cứu. Nhãn hiện nay: report/bao-cao.tex mục 4.3. -->

### 2.3. Vì sao huấn luyện lại giúp ít trên tiểu cầu?

**Mức nền thay đổi hằng đêm dù hệ số của mô hình giữ nguyên.** Mô hình dự báo phần lệch so với trung bình của 90 ngày vừa qua, sau đó cộng trung bình này trở lại. Nhóm bỏ bước đó, cho mô hình dự báo thẳng nhu cầu rồi đo lại lợi ích của huấn luyện lại mỗi 90 ngày (T5).

**Bảng 2.3. Huấn luyện lại so với học một lần**, trung bình hồi quy phân vị và LightGBM, gộp 2018 và 2019, trước chỉnh khoảng.

| Đại lượng cần dự báo | Mức giảm pinball [95%], túi |
|---|---|
| Nhu cầu | 0,092 [0,039; 0,152] |
| Phần lệch so với mức nền | −0,007 [−0,026; 0,005] |
| Chênh lệch giữa hai mức giảm, tính trước khi làm tròn | **0,100 [0,049; 0,161]** |

<!-- T/T5/comparisons.csv, pooled, mean, direct và level. Dòng chênh lệch dùng phép chính T/stars/comparisons.csv (T5). -->

- **Chỉ chênh lệch ở dòng cuối còn rõ ràng trong sáu phép so chính của vòng đầu** sau hiệu chỉnh Holm (p = 0,00564). Điều này cho biết khi nào học lại giúp nhiều hơn, chưa cho biết 90 ngày là độ dài nên dùng ở mọi nơi.
- **Nhịp 90 ngày tiết kiệm lần học (không đổi).** Chọn nhịp thưa nhất chưa kém rõ so với nhịp có pinball thấp nhất năm 2018. Nhịp 90 ngày chỉ hơn không học lại 0,0009 [−0,0160; 0,0135]. Trong sáu lần của B đủ 90 ngày để so với bản cũ, một lần kém rõ ràng, năm lần chưa phân biệt được.
- **Chạy liên tục qua năm mới vẫn chưa thấy lợi ích rõ ràng (T4).** Trung bình bảy mô hình khởi đầu, gộp 2018–2019, B so với S2 là 0,012 [−0,022; 0,043], C so với B là 0,008 [−0,036; 0,052].
- **Kết quả tùy chuỗi (T10).** Với hồng cầu tại bệnh viện, huấn luyện lại định kỳ làm pinball giảm rõ ràng dù đã chỉnh khoảng. Chưa biết vì sao hai chuỗi khác nhau. Cần đo lại ở nơi áp dụng.

<!-- T/stars/comparisons.csv, BC/nc-nhip.tex, BC/nc-ket-qua-huan-luyen-lai.tex. T10 chỉ nêu kết luận bằng lời theo phần trả lời hội đồng trong docs/ket-qua-kiem-tra-do-ben.md. -->

### 2.4. Khi nào nên đổi mô hình?

- **Chỉ vượt mức cao mới dẫn đến so mô hình (không đổi).** Trước đây, từ 6/28 ngày vượt thì học lại Ridge. Nay từ 7/28 ngày vượt thì xét so bảy mô hình. Nhóm lấy mức cao nhất chưa kém rõ so với mức có pinball thấp nhất để bớt số lần so.
- **Căn cứ của mức 7 còn yếu (T3, T6).** Khi chọn mức, nhóm lần lượt bắt đầu từ từng mô hình, chạy song song 14 ngày. Mức 7 hơn tắt cảnh báo 0,042 [0,008; 0,090] năm 2018. Sau hiệu chỉnh Holm, p = 0,231, chưa đủ bằng chứng. Bỏ đợt tháng 4 thì không còn lần đổi nào trong năm. Với mô hình khởi đầu thật, năm đó cũng không có lần đổi nào.
- **Cùng do đợt tháng 4.** So trên 28 ngày thay vì 14, 56 hay 84 ngày giảm pinball 0,052 [0,021; 0,090]. Còn chờ 14, 28 hay 56 ngày giữa hai lần so đều cho cùng kết quả ở mức 7 năm 2018.
- **Chạy song song giúp chặn lỗi (không đổi).** Trước đây chạy 14 ngày, hòa vẫn thay. Nay chọn thời gian ngắn nhất có tỷ lệ lọt chưa cao hơn rõ so với mức thấp nhất. Không chạy thì lọt 60,4%, chạy 21 ngày còn 12,0%, chạy 28 ngày còn 11,2%.

<!-- BC/nc-canh-bao.tex, BC/nc-song-song.tex, BC/nc-nhip.tex, NC/4_selected_thresholds.yaml, NC/basis/compare_days.csv, NC/basis/recheck_days.csv, T/T3/events.csv, T/t6_events.csv, T/t6_previous.csv, docs/so-can-cu.md, report/bao-cao.tex bảng 3.1. Hình 3: báo cáo 26/12, mục 3.2. -->

![Nhịp học lại, số ngày vượt mức cao và thời gian chạy song song](../figures/bao-cao-2026-12-26/ba-nguong.png)

*Hình 3. Các mức đã thử năm 2018. Chữ đậm là mức đang dùng. Trục pinball không bắt đầu từ 0.*

- **Đổi hai lần, chưa thấy lợi (không đổi).** Năm 2019, C mở cảnh báo 5 lần, so 2 lần. Lasso hơn 2,0% lúc thử, kém 0,7% trong 90 ngày sau. Ridge chỉ còn 13 ngày. C so với B là −0,011 [−0,077; 0,046].
- **Đổi cách chọn cũng chưa thấy lợi ích rõ ràng (T1, T3).** Thử 216 tổ hợp nhịp học lại, mức cảnh báo và thời gian chạy song song thì có 186 cách khác nhau. Tổ hợp đứng đầu năm 2018 chỉ đứng thứ 44 năm 2019, hơn cách đang dùng 0,010 [−0,020; 0,029]. Khi lần lượt bắt đầu bằng bảy mô hình, C so với B năm 2019 là −0,011 [−0,045; 0,014].
- **Phản ứng sớm hơn chưa giúp rõ ràng (T11).** Hạ mức xuống 4/28, so trên 14 ngày và chạy song song 7 ngày, so với C năm 2019 là 0,042 [−0,025; 0,081]. Học lại ngay khi cảnh báo so với B là −0,002 [−0,007; 0,006].
- **Chưa thấy lợi thế rõ của tháng 1 (G5).** Cho C chạy từ đầu từng tháng năm 2018 rồi chấm cùng 364 ngày năm 2019. Tháng 1 so với trung bình các tháng còn lại là −0,0001 [−0,0211; 0,0162], p sau Holm là 0,991. C có điểm cao hơn B ở cả 12 lịch, từng khoảng đều chứa 0. Các lịch dùng chung dữ liệu.
- **Bộ biến phụ thuộc vào năm chọn (T12).** Năm 2019, bộ chọn trên 2017 so với hai biến ban đầu là 0,066 [0,008; 0,129]. Sau hiệu chỉnh Holm, p = 0,16960, chưa đủ bằng chứng. Thử chọn lại biến theo cảnh báo, năm 2019 chỉ hơn C 0,013 [−0,028; 0,056]. Nhóm không thêm bước này.

<!-- BC/nc-ket-qua-doi-mo-hinh.tex, BC/vh2019-ky-su-tom-tat.tex, BC/vh2019-hoat-dong.tex. T/stars/comparisons.csv, T/T1/grid.csv, T/T1/result.yaml, T/T1/transfer.csv, T/T11/comparisons.csv, T/T12/operational_gains.csv. G/B/primary.csv (đảo chiều để nêu tháng 1 trước), G/B/descriptive.csv. -->

### 2.5. Có chặn được mô hình hỏng và lỗi phần mềm không?

- **Cổng chặn được phần lớn bản hỏng (không đổi).** Khi học lại theo lịch, hai bản cùng dự báo lại 28 ngày. Nếu lệch nhau trung bình quá 2,596 túi thì giữ bản cũ. Ngưỡng này lấy theo phân vị 95% của độ lệch giữa các bản bình thường năm 2017. Năm 2018, cổng chặn 2.765/3.311 bản cố ý làm hỏng, 484/602 bản học số liệu sai và 2/301 bản bình thường. Cổng đo độ lệch, chưa cho biết bản nào chính xác hơn.
- **Bỏ mức cho phép kém 5% khi đổi loại mô hình (không đổi).** Bản mới phải tốt hơn cả lúc so lẫn sau khi chạy song song. Trong 3.311 bản hỏng ngay từ lúc so, số lọt giảm từ 369 xuống 172. Với lỗi chỉ có khi đưa vào dùng, hai bản hòa lúc so. Giữ bản cũ khi hòa chưa có nghĩa là đã phát hiện lỗi.
- **Đã thử cài lỗi vào mã nguồn (T8).** Trong 24 lỗi, kiểm thử phát hiện trước tiên 19 lỗi, đối chiếu cấu hình phát hiện thêm 4. Lỗi ghi nhiệt độ cao nhất vào cột thấp nhất qua được cả hai bước. Đêm đầu dừng vì dữ liệu cũ đã đổi. Chưa biết với những lỗi khác thì bắt được bao nhiêu.
- **Đã quay về được bản trước.** Lệnh `rollback` có hiệu lực từ dự báo kế tiếp nếu còn đủ hồ sơ và tệp mô hình. Đã thử trực tiếp với C sau khi học lại. Với B, nhóm suy ra từ đoạn mã dùng chung.

<!-- BC/nc-ra-soat-phan.tex, NC/method_review/II/result.yaml, NC/4_gate.csv, NC/4_selected_thresholds.yaml, T/t8_faults.csv, tests/test_design.py (test_a_rollback_goes_back_one_version_also_after_a_refit). -->

### 2.6. Khi một đêm bị ngắt, có lấy lại được dự báo không?

- **C không hơn A trong phép thử cũ (không đổi).** Ngắt trước khi ghi thì cả năm cách đều thiếu dự báo tối đó.
- **Đã chạy lại trong cùng đêm trên bản sao (O2).** Gọi lại ngay không tạo dự báo. Sau khi sửa, đợi đủ 15 phút từ lúc nhận lượt và khi tiến trình cũ đã nhả khóa, người vận hành gọi lại. Cả 3 lần đều khớp sau 16,609–22,108 giây **tính từ lúc gọi lại**, chưa kể chờ, phát hiện và tìm nguyên nhân.
- **Thêm lần gọi lúc 20:30 vào cấu hình.** Nếu đã ghi dự báo hoặc đêm còn chạy thì bỏ qua. Nếu chưa ghi và đã nhả khóa thì thử lại cùng đêm. Lỗi chưa sửa có thể lặp lại. Chưa đo kết quả của lịch này trên AWS.
- **Khôi phục đủ những gì đã lưu (G14).** Dừng ghi, khôi phục vào nơi trống, cả bản trình diễn và bản PostgreSQL với kho tệp mô phỏng đều khớp từng dòng và từng tệp. Mỗi bản có đủ 372 mã truy vết trong cơ sở dữ liệu, chỉ 136 mã có tệp riêng ngay từ đầu. Phải cấp lại cấu hình bên ngoài. Chưa thử vừa ghi vừa sao lưu hay khôi phục trên AWS.

<!-- BC/vh2019-ky-su-tom-tat.tex, T/o2_drills.csv, T/o2_drill2_fixed.csv, infra/ecs/README.md, commit f3d6b13 (#45). G/D/g14_demo_*.csv và G/D/g14_postgres_*.csv. -->

### 2.7. Có kiểm tra lại được một dự báo không?

- **Truy lại được từng đêm (không đổi).** Ở S1, B và C, cả 365 đêm mỗi năm đều tìm lại được dữ liệu, mã nguồn và mô hình. Tính lại hai đêm mỗi cách mỗi năm đều khớp. Chương trình đơn giản của A không lưu đủ các phiên bản này.
- **Chưa thấy dùng thông tin tương lai ở các ngày đã thử (G9).** Tại 17 mốc, thay nhu cầu và thời tiết từ ngày cần dự báo trở đi không làm đổi dự báo của bảy mô hình, năm cách vận hành và lượt chạy đêm riêng của C. Nhóm chọn mốc sau khi biết lịch học và đổi mô hình. Chưa kiểm tra được ảnh hưởng của việc chọn biến và thông số.
- **Hướng dẫn cũ chưa đủ (O3a).** Hai tác nhân phần mềm đều phải đọc thêm mã nguồn. Cả hai làm lại được năm 2018. Chỉ một làm lại được năm 2019 sau khi tự tạo nhãn trên bản mã khác bản khóa. Chưa thử lại [hướng dẫn mới](../tai-lap.md).
- **Có thêm căn cứ nhưng không trả lời đúng nhiều hơn (O3b).** Khi trả lời câu hỏi truy vết, bên dùng hồ sơ hệ thống và bên dùng tệp của A đều đúng 14/15 câu. Dùng tệp của A cần ít bước và ít thời gian hơn. Nêu đúng rằng thiếu căn cứ cũng được tính điểm. Đây chưa phải phép thử với nhân viên bệnh viện.

<!-- BC/vh2018-ky-su-truy-vet.tex, BC/vh2019-ky-su-truy-vet.tex. G/C/G9_replay_2018.csv, G9_replay_2019.csv, G9_nights.csv. T/o3_reproduction.csv, o3_verification.csv và o3_tracing.csv. -->

### 2.8. Tốn thêm bao nhiêu công?

- **Ít lỗi thì bớt việc kiểm tra định kỳ (T7).** Năm 2019, khi không thêm lỗi, A cần 53 thao tác, C cần 2. Nếu mỗi lần thiếu ngày đều phải hỏi và chạy lại, theo cách đếm này hai bên bằng nhau ở 51 lỗi một năm. Chưa biết tần suất lỗi thật.
- **Nhiều lỗi thì thêm việc (không đổi).** Riêng 60 lần đưa lỗi số liệu vào năm 2019 làm C tốn thêm 180 thao tác, A thêm 120. Một thao tác xác nhận và một lần tìm số đúng có thể mất thời gian rất khác nhau.
- **C tốn thêm thời gian máy (không đổi).** Chạy 365 đêm năm 2019, chưa tính lần học đầu, chương trình đơn giản của A mất 20,2 giây. Nếu cũng qua vòng lặp hằng đêm thì A mất 291 giây, S1 mất 316 và C mất 347 giây. Chỉ đo một lần.

<!-- T/t7_scenarios.csv. BC/vh2019-ky-su-tom-tat.tex (thao tác), BC/vh2019-loi-so-lieu.tex (kich-ban/giay), BC/vh2019-hoat-dong.tex (thời gian trong vòng lặp). -->

### 2.9. Trên AWS đang chạy cách nào?

- **Đang dùng C, vẫn khuyên S1.** Theo quy tắc đặt trước khi gộp 2017 và 2018, chỉ kiểm tra số liệu mỗi đêm đạt tiêu chí. Mức giảm pinball của C so với A là −0,013 [−0,040; 0,014] năm 2018 và 0,005 [−0,062; 0,132] năm 2019. Chưa phân biệt được. Khi số liệu đúng, A và S1 dự báo giống nhau.
- **Có thể bỏ sót lợi ích nhỏ (T6).** Năm 2019, muốn có xác suất phát hiện 80% khi so C với A, mức giảm ước tính phải tới 3,0%. Đây là ước lượng sau khi đã có kết quả.
- **Lượt phát lại và số đêm chạy theo lịch là hai việc khác nhau (O1).** Trong lượt kiểm chứng riêng, C chạy đủ 365 đêm của năm 2019. Trên AWS, lịch bật từ 27/12. Theo [các bước triển khai](../../infra/ecs/TRIEN-KHAI.md), lịch sử dựng sẵn đến 30/11/2019, chạy thử một đêm cho 01/12/2019 rồi mới bật lịch. Lượt 20:00 ngày 28/12 dự kiến là lượt đầu tiên chạy hoàn toàn theo lịch. Chưa có kết quả đêm này. Nhóm theo dõi đến hết 26/01/2027.
- **Cần nhóm xác nhận.** Vì sao chọn C cho bản trình diễn ngày 27/12 khi khuyến nghị là S1? Kho mã ghi cách đã chọn nhưng chưa ghi lý do.

<!-- BC/nc-ra-soat-tung-phan.tex, BC/vh2018-chot-chenh-lech.tex, BC/vh2019-chenh-lech.tex, T/t6_pairs.csv. report/bao-cao.tex mục 3.2 và bảng 4.1, infra/ecs/README.md và TRIEN-KHAI.md bước 7–8. Mốc chốt trước đêm 28/12 theo nhóm. docs/ket-qua-kiem-tra-do-ben.md O1. -->

## 3. Thử thêm các mô hình ngoài hệ thống

**LSTM dự báo thẳng nhu cầu kém C rõ ràng năm 2019.** Đây là bản được chọn theo điểm năm 2017. Khi đổi sang dự báo phần lệch so với mức nền, LSTM gần C ở cả hai năm, chưa phân biệt được.

**Bảng 3. Pinball sau khi chỉnh khoảng, tính bằng túi.** Cột cuối là mức giảm khi dùng cách ở đầu dòng thay C năm 2019. Số dương có lợi cho cách đó.

| Cách dự báo | 2018 | 2019 | So với C năm 2019 [95%] |
|---|---:|---:|---|
| C | 3,918 | 4,772 | – |
| Trung bình bảy mô hình | 3,957 | 4,725 | 0,046 [−0,045; 0,166] |
| Chronos-Bolt Tiny | 3,963 | 4,824 | −0,052 [−0,202; 0,076] |
| Chronos-Bolt Small | 3,962 | 4,734 | 0,037 [−0,125; 0,202] |
| Chronos-Bolt Base | 3,936 | 4,696 | 0,075 [−0,073; 0,232] |
| LSTM, dự báo thẳng | 4,241 | 5,146 | −0,375 [−0,679; −0,065] |
| LSTM, phần lệch | 3,956 | 4,796 | −0,025 [−0,213; 0,180] |
| Rừng ngẫu nhiên, thẳng | 4,208 | 4,908 | −0,136 [−0,348; 0,084] |
| Rừng ngẫu nhiên, lệch | 4,015 | 4,765 | 0,007 [−0,136; 0,192] |
| Prophet | 4,588 | 5,317 | −0,545 [−0,934; −0,110] |
| ARIMA có biến ngoài | 4,024 | 4,949 | −0,177 [−0,340; 0,046] |

<!-- G/B/scores.csv, primary.csv, descriptive.csv (G6, đảo chiều và đổi hai đầu khoảng). G/E/scores.csv, primary.csv, descriptive.csv (G15). T/T3/comparisons.csv, average-C, quantile_regression. Chênh lệch tính trước khi làm tròn. -->

- **Mô hình học sẵn (G6).** Chronos-Bolt chỉ nhận lịch sử nhu cầu. Phép chính với Tiny chưa phân biệt được sau khi hiệu chỉnh chung với G5 (p = 0,921). Small và Base được thêm sau khi xem Tiny. Chưa loại trừ khả năng mô hình đã gặp chuỗi này khi học trước.
- **Mô hình có thêm lịch và thời tiết (G15).** Chỉ phép so với LSTM dự báo thẳng là phép chính của đợt này (p sau Holm = 0,017). Khoảng của Prophet cũng nằm dưới 0 nhưng chỉ để mô tả. Riêng với LSTM và rừng ngẫu nhiên, kết quả gợi ý cách dùng mức nền có thể quan trọng hơn việc chọn giữa hai họ mô hình.
- **Có bốn cách có điểm thấp hơn C nhưng chưa phân biệt được.** Đó là Small, Base, rừng dự báo lệch và trung bình bảy mô hình năm 2019. Cả bốn khoảng chênh lệch đều chứa 0.
- **ARIMA có biến ngoài báo không hội tụ ở mọi lần học ban đầu.** Giữ bậc cũ, chuẩn hóa biến rồi ước lượng bằng SARIMAX thì cả 14 lần đều hội tụ. Chưa phân biệt được với bản cũ hay C. Đây là kiểm tra thêm sau khi có kết quả, bảng giữ số ban đầu.

<!-- G/B/primary.csv, G/E/primary.csv, fits.csv, arimax_fits.csv và arimax_check.csv. docs/ket-qua-bo-sung-B.md, docs/ket-qua-bo-sung-E.md. -->

## 4. Những gì chưa kết luận được

Nhóm đặt các câu hỏi [kiểm tra độ bền](../ket-qua-kiem-tra-do-ben.md) sau khi đã biết kết quả hai năm. Trong 34 phép so cũ tính lại được, không phép nào còn rõ sau hiệu chỉnh theo từng nhóm. Có 59 phép khác thiếu điểm từng ngày. Các lỗi đưa vào không cho biết tần suất lỗi ngoài thực tế.

- **Chờ hỏi giảng viên (G1).** Chưa thử đợt biến động nhu cầu mạnh hơn mức có thật.
- **Không làm tiếp G2, G3, G7.** Theo nhận định của nhóm, số liệu đến muộn, nhu cầu dự báo thêm chuỗi khác và lỗi khó nhận ra ít có khả năng xảy ra. Chưa đo các khả năng này. G3 đã có một phần dự báo.
- **Ngoài phạm vi (G4).** Chỉ dự báo ngày kế tiếp, chưa thử trước 2 đến 7 ngày.
- **Dừng G11.** Nhóm giữ phép cài lỗi T8, chưa đo khả năng phát hiện lỗi nói chung của bộ kiểm thử.
- **Chưa có kết luận về tồn kho (G10), chịu tải (G12) và an toàn truy cập (G13).** Nhóm dừng trước khi dùng kết quả mô phỏng tồn kho và quét thư viện. Chưa thử tải. Riêng lần quét hằng tuần vừa phát hiện thêm cảnh báo mức HIGH ở image Grafana. Nhóm đang chuẩn bị bản sửa riêng.

<!-- T/t6_previous.csv. Phạm vi và lý do: docs/ket-qua-kiem-tra-do-ben.md mục 5. Tình trạng quét Grafana theo thông tin nhóm ngày 28/12, không phải kết quả G13. -->

## 5. Vấn đề cần trao đổi và kế hoạch

**Cần trao đổi với giảng viên**

1. Có nên tạo đợt nhu cầu tăng giả để đo khi nào cần học lại, hay chỉ kết luận trên các đợt có thật?
2. Khi khoảng của S1 quá hẹp nhưng chỉnh khoảng lại làm pinball kém đi trên năm chọn, nên ưu tiên tiêu chí nào để thử trên dữ liệu mới?
3. Với lợi ích về kiểm tra số liệu và truy vết, cần đo thêm gì với người trực tiếp nhập số và người dùng dự báo ở bệnh viện?

**Kế hoạch**

1. Theo dõi từng đêm trên AWS, ghi số đêm có dự báo đúng giờ, số đêm lỗi và thời gian chạy.
2. Kiểm tra lại image Grafana sau khi sửa. Xem cách đối chiếu riêng hai cột cấp cứu và thường.
3. Ghi rõ lý do dùng C cho bản trình diễn và tách lý do đó khỏi khuyến nghị của nghiên cứu.
