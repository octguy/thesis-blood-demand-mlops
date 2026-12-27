# Giao thức kiểm tra độ bền của phương pháp

**Khóa ngày 27/12/2026, 14:48 UTC, sau hai lượt rà soát độc lập và trước khi chạy phép thử nào dưới đây** (nhãn `robustness-protocol-locked`). Mã commit của bản khóa được ghi trong mọi kết quả. Đổi quy tắc sau khi đã thấy kết quả thì ghi vào mục "Thay đổi", không sửa phần đã khóa.

## Vì sao cần vòng này

1. Nhịp huấn luyện lại, mức cảnh báo và số ngày shadow được chọn **lần lượt**. Tác động khi đổi cùng lúc chưa được đo.
2. So sánh đủ năm cách (A đến C) và toàn bộ năm 2019 mới chỉ chạy từ mô hình tốt nhất của 2018, trong khung một năm mà mô hình cố định vẫn theo kịp. Riêng C so với B đã chạy từ cả bảy mô hình trên 2017 và 2018.
3. Mọi mô hình dự báo phần lệch so với trung bình 90 ngày. Mức nền này tự đổi mỗi đêm, nên có thể đã làm thay phần việc của huấn luyện lại.
4. "Chưa phân biệt được" chưa kèm câu trả lời: nghiên cứu này đủ sức thấy khác biệt lớn cỡ nào?
5. Lợi ích rõ nhất là chặn dữ liệu sai, nhưng số lần sai trong thực tế có thể rất thấp.
6. Biến đầu vào chỉ được chọn trên một năm và không bao giờ được chọn lại.

## Quy ước chung

- **Không phép nào ở đây được đổi một thiết lập đang dùng hay khuyến nghị đã khóa.** Ngoại lệ duy nhất, chỉ thêm một chức năng ở trạng thái tắt, ở T12.6. Năm 2018 đã dùng để chọn, năm 2019 đã được xem. Không gọi năm nào là dữ liệu chưa thấy.
- Kết quả được báo dù C thắng hay thua.
- Chỉ dùng nhu cầu thật của bộ Zenodo 14651033, trừ T10 (hồng cầu của bệnh viện). Không nhân, không thêm nhu cầu giả.
- **Số đo chính:** pinball trung bình ba phân vị 0,1, 0,5, 0,9 của khoảng **người dùng thấy**, trừ T5 và T12.1 đến T12.5 (trước khi chỉnh khoảng). Kèm MAE, độ phủ, độ rộng; ở T2, T3, T4 kèm pinball riêng của phân vị 0,1 và 0,9 và điểm khoảng Winkler 80%. Chênh lệch dương là phương án nêu trước tốt hơn.
- **Khoảng tin cậy 95%:** bootstrap theo cặp, khối 14 ngày (kèm 7 và 28), 10.000 lần, hạt giống 42. Khối không vắt qua ranh giới hai năm hay ngày khuyết 01/03/2019 (hàm `contiguous_block_indices`). Khi gộp hai năm: lấy mẫu lại **riêng trong từng năm** rồi lấy trung bình theo số ngày chấm được.
- **Trung bình bảy mô hình khởi đầu:** lấy trung bình theo ngày trước, rồi mới lấy mẫu lại ngày. Bảy mô hình là cố định, không đại diện cho mọi mô hình. Với cách có đổi mô hình, khoảng tin cậy có điều kiện theo các đợt đổi đã xảy ra, nên luôn báo kèm **số đợt đổi độc lập**.
- Bốn cách kết luận như cũ: có lợi rõ; kém rõ; không có khác biệt nào xảy ra; chưa đủ bằng chứng.
- **Sáu phép so chính** (đánh dấu ★) dùng 50.000 lần lấy mẫu lại và p hai phía quy tâm: $p = \frac{1 + \#\{|d^*_b - \bar d^*| \ge |\hat d|\}}{B+1}$, rồi hiệu chỉnh chung bằng Holm ở mức 5%. Kết luận của phép ★ dựa vào p đã hiệu chỉnh, không dựa vào khoảng 95%. Khác biệt bằng 0 ở mọi ngày: p = 1 và vẫn được đếm. Khoảng tin cậy khối 14 ngày chỉ đạt khoảng 92 đến 94% trong thử nghiệm trước, nên mức 5% là gần đúng; báo kèm p với khối vòng, quấn kín trên chuỗi ngày chấm được của từng năm, để mọi ngày có xác suất chọn bằng nhau. Các phép còn lại chỉ để mô tả, không hiệu chỉnh, và phải ghi như vậy.
- **Ngày 01/03/2019** không có số thật: điền bằng số của 7 ngày trước chỉ để tạo biến cho các ngày sau; loại khỏi tập học, khỏi 56 sai số chỉnh khoảng, khỏi chấm điểm và mọi phép đếm ngày, đúng như [giao thức 2019](giao-thuc-2019-v2.md), mục 1.
- **Phát lại:** T1, T2, T3, T4 và T11.2 dùng `bloodcast.policy.replay` trên dự báo cuốn chiếu cố định. T11.3 và T12.6 cần vòng lặp riêng, và ở thiết lập đang dùng phải cho đúng kết quả của `policy.replay`. Bản phát lại **không** gồm cổng chặn huấn luyện lại; với T3 và T4, ghi riêng những lần cổng sẽ chặn. Cổng mới chỉ được thấy không chặn lần nào trong 2019 khi bắt đầu từ hồi quy phân vị.
- **Khởi động việc chỉnh khoảng** (11/09 đến 31/12 năm trước) dùng đúng nhịp của ô đó. Không huấn luyện lại: học một lần trước 11/09 cho đoạn khởi động và một lần trước 01/01 cho năm được chấm, như S2.
- Bản phát lại với thiết lập đang dùng phải trùng dự báo đã lưu của nghiên cứu 2018 và 2019 (sai lệch không quá 1e-8). Không trùng thì dừng, không báo kết quả.
- Mọi số nằm trong tệp kết quả kèm lệnh tạo ra nó, trong `reports/thesis_study/robustness/`.

## T1. Chọn lần lượt có bỏ sót tổ hợp tốt hơn không?

Lưới đầy đủ: nhịp {1, 3, 7, 30, 90, không} × cảnh báo {không, 4, 5, 6, 7, 8} × shadow {0, 7, 14, 21, 28, 42} = 216 ô, trong đó 186 ô khác nhau (không cảnh báo thì shadow không có tác dụng). Các số khác giữ nguyên. Điểm của một ô là trung bình bảy mô hình khởi đầu, tính riêng từng năm 2018 và 2019. Lệch không quá 1e-12 là bằng nhau: lấy nhịp thưa hơn (không > 90 > 30 > 7 > 3 > 1), rồi mức cảnh báo cao hơn (không > 8 > 7 > 6 > 5 > 4), rồi shadow dài hơn.

1. Thứ hạng của thiết lập đang dùng (90, 7, 28) trong 186 ô của 2018, và số ô không kém rõ so với ô tốt nhất.
2. Tác động chính và tương tác, từng năm: phân tích phương sai cân bằng trên 180 ô có cảnh báo (6 × 5 × 6), báo tỷ lệ tổng bình phương của ba tác động chính, ba tương tác đôi và phần còn lại, cộng đủ 100%, không kiểm định. Tác động của việc có hay không có cảnh báo báo riêng theo từng nhịp.
3. Độ ổn định: tương quan hạng Spearman giữa 2018 và 2019 của 186 ô.
4. ★ **Cách chọn có chuyển sang năm sau được không:** ô tốt nhất của 2018 so với thiết lập đang dùng, chấm trên 2019. Kèm theo, chỉ mô tả: ô tốt nhất của 2018 trong các ô có shadow từ 28 ngày. Thiết lập đang dùng không được chọn để có pinball thấp nhất: nhịp là nhịp thưa nhất không kém rõ, shadow được chọn để chặn mô hình hỏng. Lưới này không đo việc chặn đó.

## T2. Phần nào của C tạo ra khác biệt?

Tám tổ hợp có hoặc không của: chỉnh khoảng 56 ngày, huấn luyện lại 90 ngày, cảnh báo mức 7 kèm so bảy mô hình và shadow 28 ngày. Trên 2018 và 2019, từ mô hình khởi đầu đang dùng và từ trung bình bảy mô hình. Tác động của một phần là trung bình chênh lệch giữa có và không có phần đó qua bốn tổ hợp của hai phần kia, kèm khoảng tin cậy 95%. Khi tắt huấn luyện lại mà bật cảnh báo, cả bảy mô hình giữ bản học đến hết năm trước. Khi tắt chỉnh khoảng, cảnh báo đếm trên cận trên gốc. Kiểm tra dữ liệu không nằm trong phép này vì trên dữ liệu đúng nó không đổi dự báo.

## T3. Bắt đầu bằng mô hình khác thì C có đưa về mô hình tốt không?

Lần lượt bắt đầu từ từng mô hình, năm 2019: cố định có chỉnh khoảng, B, C.

★ C so với B trên 2019, trung bình **cả bảy** mô hình khởi đầu. Chỉ mô tả: riêng hồi quy phân vị, trung bình sáu mô hình còn lại, từng mô hình, và năm 2018. (Bản nháp đầu lấy sáu mô hình làm phép chính; đã đổi vì biết trước C thua khi bắt đầu từ hồi quy phân vị năm 2019.)

Đếm: số lần đổi; số đợt độc lập (các lần đổi sang cùng một mô hình trong vòng 14 ngày kể từ lần đầu, qua mọi mô hình khởi đầu); tỷ lệ lần đổi đúng hướng, tức mô hình mới có pinball người dùng thấy thấp hơn mô hình cũ trên 90 ngày chấm được kể từ ngày đổi, cả hai được theo dõi cố định, không xét lần đổi sau (chỉ các lần còn đủ 90 ngày). Một đợt là đúng hướng nếu pinball trung bình của các lần đổi còn đủ ngày trong đợt giảm; đợt không có lần nào đủ ngày thì không tính.

**Mốc đơn giản, chỉ mô tả:** trung bình đều từng phân vị của bảy mô hình nhịp 90 ngày rồi chỉnh khoảng như B, so với B và C. Nếu mốc này tốt bằng C thì việc chọn mô hình không phải là cách duy nhất để dùng bảy mô hình.

## T4. Một mô hình để càng lâu có càng kém không?

Bảy mô hình học từ 30/01/2016 đến hết 31/12/2016, rồi chạy liền 01/01/2017 đến 31/12/2019. Lịch 90 ngày tính liên tục từ 01/01/2017. Các cách: (1) để nguyên; (2) để nguyên có chỉnh khoảng; (3) B; (4) C đầy đủ. Chỉ mô tả: (5) như (3) nhưng chỉ học 337 ngày gần nhất, để tách việc dữ liệu mới hơn khỏi việc có nhiều dữ liệu hơn; và mốc trung bình đều bảy mô hình như ở T3.

★ B so với (2), gộp 2018 và 2019, trung bình bảy mô hình.
★ C so với B, cùng ngày, cùng cách. (C so với (2) báo kèm, chỉ mô tả.)

Báo từng năm để thấy tuổi mô hình có làm chênh lệch lớn dần không. Năm 2017 chỉ để tham khảo vì bộ biến và thông số được chọn trên năm này; mô hình đang dùng và bước chỉnh khoảng của C ngày 01/01/2018 mang theo lịch sử của 2017. Mô hình đầu tiên chỉ có 11 tháng dữ liệu, không có tháng 01.

## T5. Mức nền 90 ngày có làm thay việc của huấn luyện lại không?

Hai mô hình định trước: hồi quy phân vị (tuyến tính) và LightGBM (cây). Cùng các dòng học từ 30/01/2016 đến hết năm trước, dự báo không âm. Hai cách đặt bài toán: như hiện nay; và dự báo thẳng nhu cầu (không mức nền), với `dev_lag_*` và `dev_roll_mean_7` được thay bằng `lag_*` và `roll_mean_7`. Hai nhịp: không huấn luyện lại, 90 ngày. Pinball trước khi chỉnh khoảng.

★ $D = (\text{thẳng, không} - \text{thẳng, 90}) - (\text{mức nền, không} - \text{mức nền, 90})$, trung bình hai mô hình, gộp 2018 và 2019. Dương nghĩa là huấn luyện lại có lợi nhiều hơn khi không có mức nền. Bắt buộc báo riêng từng mô hình và từng năm, vì mô hình tuyến tính vẫn bám mức qua nhu cầu gần nhất còn mô hình cây không vượt được mức đã thấy.

Thông số được dò cho cách đang dùng, nên cách không có mức nền bị thiệt. Vì vậy chỉ so **lợi ích của huấn luyện lại**, không kết luận cách nào dự báo tốt hơn.

## T6. Nghiên cứu này đủ sức thấy khác biệt cỡ nào?

Từ điểm từng ngày đã lưu, trừ mục 6.

1. Với sáu cặp so đã định trước của mỗi năm: khác biệt nhỏ nhất thấy được với xác suất 80%, theo hai hướng, từ phân phối bootstrap quy tâm: $q_{0,975} - q_{0,20}$ và $q_{0,80} - q_{0,025}$; đặt cạnh 2,8 lần độ lệch chuẩn. Tính theo túi và theo phần trăm pinball của cách làm mốc trong cặp. Cặp trùng hoàn toàn ghi "không có sai khác để ước lượng". Đây là ước lượng sau khi đã có số liệu.
2. Mức kém hơn lớn nhất còn chưa bị loại trừ (đầu dưới của khoảng tin cậy). **Không** chọn ngưỡng "tương đương" sau khi đã biết kết quả.
3. Kiểm định Diebold–Mariano hai phía, hiệu chỉnh Harvey–Leybourne–Newbold với tầm dự báo 1 ngày (hệ số $\sqrt{(T-1)/T}$, phân phối $t_{T-1}$), phương sai Newey–West với trọng số Bartlett, độ trễ 13 ngày (kèm 6 và 27), ghép theo ngày lịch. Cặp trùng hoàn toàn thì không tính. Ghi rõ kiểm định giả định chênh lệch ổn định theo thời gian, điều không đúng khi mô hình bị đổi giữa năm.
4. Holm và Benjamini–Hochberg ở mức 5%, công thức p ở trên, 50.000 lần, tách theo từng họ quyết định của giao thức gốc: bộ biến trên 2018 ($m = 7$ mô hình); nhịp huấn luyện lại của mô hình khởi đầu ($m = 5$: bốn nhịp khác và "không", so với nhịp có pinball thấp nhất); mức cảnh báo, trung bình bảy mô hình khởi đầu, shadow 14 ngày như lúc chọn ($m = 5$: mức 4 đến 8 so với không cảnh báo; kèm bản shadow 28 ngày); sáu cặp chính sách 2018; sáu cặp 2019. Cặp trùng hoàn toàn giữ p = 1. Phép nào không còn điểm từng ngày thì liệt kê là không tính lại được.
5. Mức cảnh báo 7 của 2018, C so với B, shadow 28 ngày (kèm 14 ngày): mọi lần đổi thuộc **một** đợt, nên không thể lấy mẫu lại theo đợt. Bỏ các lần đổi xuất phát từ cảnh báo mở trong tháng 4/2018 rồi tính lại chênh lệch và khoảng tin cậy.
6. Tập mô hình tốt nhất (Model Confidence Set, Hansen và cộng sự 2011, 90%, thống kê khoảng $T_R$, kèm $T_{max}$, khối 14 ngày, 10.000 lần, hạt giống 42) của bảy mô hình nhịp 90 ngày sau chỉnh khoảng, riêng 2018 và 2019, từ dự báo của T3.

## T7. Phải có bao nhiêu lỗi mỗi năm thì hệ thống mới đáng công?

Từ kết quả đưa lỗi vào đã có của 2018 và 2019 (ngày 15), cho 0, 1, 2, 6, 12, 24, 52 và 100 lỗi mỗi năm. Tách năm loại lỗi dữ liệu khỏi việc hệ thống ngừng. Với từng lịch kiểm tra của A (tháng, tuần, ngày): số túi lệch tránh được, số dự báo sai tránh được, và số thao tác $c_0 + k c_1$ ($c_0$: năm không lỗi; $c_1$: trung bình mỗi lỗi, tính với đủ 12 tháng và khi bỏ tháng 12). Tìm $k$ mà thao tác của C bằng của A, ghi "không có điểm cắt" khi không có. Ghi rõ: trên năm loại lỗi dữ liệu, S1, B và C làm giống nhau, nên lợi ích này thuộc bước kiểm tra dữ liệu. Giả định tác động cộng dồn; không quy ra tiền.

Theo người làm khóa luận (27/12/2026), ở bệnh viện của đề tài lỗi rất hiếm vì sổ được đối chiếu chặt. Đây là lời kể, chưa có số đếm, và phải được ghi như vậy.

## T8. Lỗi trong phần mềm được bắt ở đâu?

Một agent chỉ được đọc mô tả hệ thống và mã nguồn, **không** được đọc mã kiểm thử, lập danh sách 24 lỗi thuộc sáu nhóm: đơn vị và phép tính; lệch ngày; biến đầu vào; mô hình sai hoặc cũ; ghi và đọc kho; cấu hình. Danh sách được khóa bằng mã băm (`ee7e4d536538ad21a51d…`) rồi mới cài, mỗi lỗi một bản sao mã nguồn. Ghi mọi nơi bắt được và nơi đầu tiên: kiểm thử tự động, kiểm tra trong đêm, cổng huấn luyện lại, shadow, cảnh báo, chương trình kiểm chứng độc lập, hoặc không nơi nào. Kiểm thử của một lỗi dừng ở lần hỏng đầu tiên không phải là so tệp; "không bắt được" chỉ được ghi khi đã chạy hết. Lỗi không cài được thì ghi lý do, không thay bằng lỗi dễ hơn. Kết quả chỉ nói về 24 lỗi này.

## T9. Khoảng dự báo đáng tin đến đâu?

Mô tả, không kiểm định, cho A, S2, B, C, hai năm: tỷ lệ ngày có $y \le \hat q$ ở từng phân vị; độ phủ theo quý, theo thứ, theo ba nhóm bằng nhau của **trung vị dự báo của A trong năm đó** (bốn cách được so trên cùng các ngày; bằng nhau thì theo ngày); chuỗi ngày liên tiếp dài nhất vượt cận trên, và nằm ngoài khoảng. Ngày 01/03/2019 ngắt chuỗi.

## T10. Hồng cầu của bệnh viện: phần nào làm C tốt hơn?

Chỉ chạy ở nơi được phép và chỉ báo kết luận bằng chữ. Đã biết C tốt hơn S1 rõ, nhưng chưa tách được phần nào tạo ra. Chạy thêm S2 và B trên cùng các đêm, cùng thiết lập. So S2 với S1, B với S2, C với B, C với S1 bằng pinball người dùng thấy, kèm MAE và độ phủ, cùng cách tính khoảng tin cậy. Không con số nào ra khỏi `data/private_reports/`.

## T11. Phát hiện và phản ứng nhanh hơn có giúp không?

Câu hỏi của người làm khóa luận ngày 27/12/2026: vì sao có ít cảnh báo giữa hai lần huấn luyện lại, và MLOps không phải nên phản ứng nhanh hơn sao? Trung bình bảy mô hình khởi đầu, năm 2018 và 2019, chỉ để mô tả.

1. **Mức trần theo khối 28 ngày:** dự báo nhịp 90 ngày đã chỉnh khoảng riêng cho từng mô hình; chia năm thành các khối 28 ngày chấm được liên tiếp từ 01/01, khối cuối nhận cả ngày dư; mỗi khối dùng mô hình tốt nhất của chính khối đó; so với B. Dùng thông tin tương lai, nên không phải một chính sách; chỉ là mức trần cho việc đổi theo khối cố định.
2. **Phản ứng nhanh:** cảnh báo 4 trong 28 ngày, so mô hình trên 14 ngày, shadow 7 ngày, hai lần so cách nhau 7 ngày; so với thiết lập đang dùng và với B.
3. **Cảnh báo thì huấn luyện lại ngay:** khi cảnh báo mức 7 mở, mô hình đang dùng được học lại đến hết ngày hôm trước và dùng ngay, rồi đếm lại 90 ngày lịch từ đó; không so mô hình khác, không shadow. Hai lần huấn luyện **do cảnh báo** cách nhau ít nhất 28 ngày lịch; lần theo lịch không bị tính. 56 sai số chỉnh khoảng được giữ qua lần huấn luyện, như B. So với B.
4. **Độ trễ:** các đợt tăng của 2018 trong `reports/thesis_study/method_review/IIIa/rises.csv` và các đợt tăng của 2019 tìm bằng đúng hàm đó trên chuỗi 2017 đến 2019 (ngày 01/03/2019 đã điền). Với đợt bắt đầu ngày $t_0$, mức tăng $\Delta y$ là trung bình 28 ngày từ $t_0$ trừ 28 ngày trước đó. Với từng mô hình khởi đầu ở C: cảnh báo mức 7 có mở mới trong 56 ngày kể từ $t_0$ không, sau bao nhiêu ngày; báo số mô hình có mở, trung vị và khoảng của độ trễ. Tại $t_1 = t_0 + 27$ (hoặc ngày cuối năm nếu sớm hơn), báo cho mọi đợt, trung bình bảy mô hình ở B: thay đổi của mức nền 90 ngày từ $t_0$ đến $t_1$ (kèm tỷ số với $\Delta y$), thay đổi của phần cận trên được nới thêm do chỉnh khoảng, và phần nới thêm đó tại $t_1$.

## T12. Cách chọn biến có phụ thuộc quá nhiều vào năm dùng để chọn không?

Câu hỏi của người làm khóa luận ngày 27/12/2026. Đã biết: nhóm biến được chọn trên riêng năm 2017, chỉ cần pinball giảm là được thêm, không cần giảm rõ; trên 2018 chỉ một trong bảy mô hình được lợi rõ; bộ biến không bao giờ được chọn lại khi vận hành.

Tính dự báo cuốn chiếu cho **mọi** tổ hợp của sáu nhóm biến (64 tổ hợp, luôn kèm hai biến ban đầu), bảy mô hình, ba năm 2017, 2018, 2019, huấn luyện lại mỗi 30 ngày, thông số của bước 1, pinball trước khi chỉnh khoảng, như [giao thức so sánh](giao-thuc-so-sanh.md). Bằng nhau thì theo thứ tự nhóm trong `thesis_study.yaml`, và không thêm nhóm nếu pinball không giảm.

1. **Bảng chuyển năm:** chạy đúng quy tắc chọn cũ trên từng năm, rồi chấm bộ được chọn trên hai năm còn lại, cạnh hai mốc: chỉ hai biến ban đầu, và cả sáu nhóm.
2. ★ Bộ chọn trên 2017 so với hai biến ban đầu, chấm trên **2019**, trung bình bảy mô hình. Kèm theo, chỉ mô tả: cùng phép so với thông số đã dò ở bước 2.
3. **Độ ổn định:** lấy mẫu lại các khối 14 ngày của năm 2017 1.000 lần (hạt giống 42, cùng các khối cho mọi tổ hợp và mô hình) và chọn lại mỗi lần. Báo tỷ lệ mỗi nhóm được chọn và tỷ lệ ra đúng bộ đang dùng.
4. **Cái giá của việc chọn sai:** trên 2019, chênh lệch giữa bộ đang dùng và (a) bộ tốt nhất trong 64 tổ hợp của chính 2019, (b) bộ mà quy tắc cũ chọn trên chính 2019. Cả hai dùng thông tin tương lai.
5. **Có nên chọn lại biến khi vận hành không:** bộ chọn trên 2018 so với bộ chọn trên 2017, cùng chấm trên 2019. Chỉ mô tả.
6. **Nếu đưa việc chọn biến vào hệ thống thì sao?** Phần này dùng nhịp 90 ngày và thông số đang dùng của hệ thống cho cả 64 tổ hợp, chạy riêng từng năm 2017, 2018, 2019 như cách chạy của nghiên cứu, nên C ở đây phải trùng C thật; năm 2017 chỉ để có đủ 365 ngày trước cho 2018. Việc chọn biến, phép so 28 ngày và shadow chấm bằng pinball trước khi chỉnh khoảng, như C; cảnh báo và kết quả cuối dùng khoảng người dùng thấy. Phát lại trên 2018 và 2019, từ bảy mô hình khởi đầu với bộ biến đang dùng:
   - **C+lịch:** ở mỗi lần huấn luyện lại sau lần đầu, chọn lại biến cho từng mô hình trên 365 ngày chấm được gần nhất, kết thúc ngày $T-1$, rồi dùng bộ mới từ lần huấn luyện đó.
   - **C+cảnh báo:** khi một phép so mở ngày $T$, chọn lại biến cho cả bảy mô hình trên 365 ngày chấm được **kết thúc ngay trước ngày đầu của 28 ngày chấm được dùng để so** (thường là $T-29$), không trùng ngày nào. Bảy ứng viên với bộ mới được so với mô hình đang dùng (giữ bộ cũ) trên 28 ngày đó, rồi chạy shadow 28 ngày như C. Ứng viên cùng loại với mô hình đang dùng nhưng khác bộ biến là hợp lệ; trùng cả hai thì không mở shadow.
   Dự báo dùng để chọn, so và chỉnh khoảng luôn là dự báo ngoài mẫu của đúng bộ biến đó. Báo chênh lệch với C, số lần bộ biến đổi, số bộ bị thay rồi quay lại, và số lần huấn luyện cần thêm.

   **Đưa vào hệ thống.** Theo quyết định của người làm khóa luận (27/12/2026, trước khi chạy), chỉ **C+cảnh báo** có thể được thêm, ở trạng thái **tắt**, khi pinball trung bình bảy mô hình của nó không cao hơn C ở cả hai năm và thấp hơn C ở ít nhất một năm; "cao hơn" và "thấp hơn" theo `policy.beyond_rounding`. Điều kiện này dễ đạt: nếu thật ra không có lợi gì, nó vẫn có thể đạt với xác suất khoảng 25 đến 50%. Vì vậy đạt điều kiện chỉ cho phép thêm chức năng thử nghiệm. **Khuyên bật** đòi hỏi đầu dưới của khoảng tin cậy 95%, gộp hai năm, lớn hơn 0 và cùng hướng ở cả hai năm.

## Vận hành và kiểm tra bởi agent

- **O1.** Nhật ký vận hành trên AWS đến ngày 26/01/2027: đêm đúng giờ, đêm lỗi, thời gian mỗi đêm.
- **O2.** Diễn tập trên một bản sao, không phải Production: mất kết nối kho; ngắt giữa đêm; quay về mô hình trước; tạm dừng và bật lại; khôi phục từ bản sao lưu vào kho trống; quay về bản phần mềm trước. Đo thời gian đến khi có lại dự báo đúng, mỗi việc ba lần.
- **O3.** Ba agent không biết gì về dự án tái lập kết quả chính chỉ từ hướng dẫn trong kho mã. Ba agent khác trả lời năm câu hỏi truy vết, một lần với hệ thống, một lần chỉ với tệp mà cách A để lại. Đếm câu đúng và số bước. **Agent không phải người**: kết quả nói hướng dẫn và bằng chứng có đủ hay không, không nói người mất bao lâu.

## Điều phải nói khi báo cáo

- Vòng này được viết sau khi biết kết quả chính của 2018 và 2019, và sau khi đo trên 2018 rằng dự báo của mô hình cây đổi nhiều hơn mô hình tuyến tính khi huấn luyện lại (`~/thesis-runs/model_reaction_2018`).
- Cách đang dùng được chọn trên 2018, nên T1 trên 2018 thiên vị cho nó.
- Bản nháp được rà soát độc lập hai lượt ngày 27/12/2026, trước khi chạy: 28 điểm rồi 8 điểm, trong đó có rò rỉ dữ liệu ở C+cảnh báo và một phép so chính thiên vị cho C. Các điểm này đã được sửa trước khi khóa.
- "Chưa đủ bằng chứng" không phải là "đã chứng minh không có lợi".

## Thay đổi

- **27/12/2026, sau khi chạy, trước khi công khai:** bỏ số đêm của lượt chạy hồng cầu khỏi mục T10, vì con số đó đến từ dữ liệu riêng của bệnh viện. Không quy tắc nào đổi. Kết quả ghi mã bản khóa gốc `f16549e`, chỉ lưu ở máy của nhóm; bản công khai tương ứng là `659d584`, chỉ khác đúng con số này.
