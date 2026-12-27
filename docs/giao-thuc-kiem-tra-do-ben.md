# Giao thức kiểm tra độ bền của phương pháp

**Bản nháp ngày 27/12/2026, viết trước khi chạy phép thử nào dưới đây.** Khóa khi rà soát độc lập xong; mã commit của bản khóa được ghi trong mọi kết quả. Đổi quy tắc sau khi đã thấy kết quả thì ghi vào mục "Thay đổi", không sửa phần đã khóa.

## Vì sao cần vòng này

1. Nhịp huấn luyện lại, mức cảnh báo và số ngày shadow được chọn **lần lượt**. Tác động khi đổi cùng lúc chưa được đo.
2. C chỉ được so với các cách khác khi xuất phát từ mô hình tốt nhất của 2018, trong hai năm mà mô hình cố định vẫn theo kịp.
3. Mọi mô hình dự báo phần lệch so với trung bình 90 ngày. Mức nền này tự đổi mỗi đêm, nên có thể đã làm thay phần việc của huấn luyện lại.
4. "Chưa phân biệt được" chưa kèm câu trả lời: nghiên cứu này đủ sức thấy khác biệt lớn cỡ nào?
5. Lợi ích rõ nhất là chặn dữ liệu sai, nhưng số lần sai trong thực tế có thể rất thấp.

## Quy ước chung

- **Không phép nào ở đây được đổi một thiết lập đang dùng hay khuyến nghị đã khóa.** Đây là kiểm tra độ bền. Năm 2018 đã dùng để chọn, năm 2019 đã được xem. Không gọi năm nào là dữ liệu chưa thấy.
- Kết quả được báo dù C thắng hay thua.
- Chỉ dùng nhu cầu thật của bộ Zenodo 14651033. Không nhân, không thêm nhu cầu giả.
- Số đo chính: pinball trung bình ba phân vị 0,1, 0,5, 0,9 của khoảng **người dùng thấy**, trừ T5. Kèm theo MAE, độ phủ, độ rộng khoảng. Chênh lệch dương là phương án nêu trước tốt hơn.
- Khoảng tin cậy 95%: bootstrap theo cặp, khối 14 ngày (kèm 7 và 28), 10.000 lần, hạt giống 42. Khối không vắt qua hai lần chạy riêng. Trung bình bảy mô hình: lấy trung bình theo ngày trước, rồi mới lấy mẫu lại ngày.
- Bốn cách kết luận như cũ: có lợi rõ; kém rõ; không có khác biệt nào xảy ra; chưa đủ bằng chứng.
- **Sáu phép so chính** (đánh dấu ★) được hiệu chỉnh chung bằng Holm ở mức 5%, với p hai phía từ chính bootstrap khối 14. Các phép còn lại chỉ để mô tả, không hiệu chỉnh, và phải ghi như vậy.
- Ngày 01/03/2019 không có số thật: điền bằng số của 7 ngày trước cho đầu vào, không chấm.
- Chính sách được phát lại bằng `bloodcast.policy.replay` từ dự báo cuốn chiếu. Bản phát lại **không** gồm cổng chặn huấn luyện lại; trên dữ liệu đúng, cổng không chặn lần nào trong 2019.
- Bản phát lại với thiết lập đang dùng phải trùng dự báo đã lưu của nghiên cứu 2018 và 2019 (sai lệch không quá 1e-8). Không trùng thì dừng, không báo kết quả.
- Mọi số nằm trong tệp kết quả kèm lệnh tạo ra nó, trong `reports/thesis_study/robustness/`.

## T1. Chọn lần lượt có bỏ sót tổ hợp tốt hơn không?

Lưới đầy đủ: nhịp {1, 3, 7, 30, 90, không} × cảnh báo {không, 4, 5, 6, 7, 8} × shadow {0, 7, 14, 21, 28, 42} = 216 ô, trong đó 186 ô khác nhau (không cảnh báo thì shadow không có tác dụng). Các số khác giữ nguyên. Chạy từ cả bảy mô hình khởi đầu, trên 2018 và trên 2019, mỗi năm một lần chạy riêng.

1. Thứ hạng của thiết lập đang dùng (90, 7, 28) trên 2018, và số ô không kém rõ so với ô tốt nhất.
2. Tác động chính và tương tác: phân tích phương sai trên bảng trung bình của các ô. Báo tỷ lệ của từng phần, không kiểm định.
3. Độ ổn định: tương quan hạng Spearman giữa pinball 2018 và 2019 của 186 ô.
4. ★ **Cách chọn có chuyển sang năm sau được không:** ô tốt nhất của 2018 so với thiết lập đang dùng, chấm trên 2019, trung bình bảy mô hình khởi đầu.

## T2. Phần nào của C tạo ra khác biệt?

Tám tổ hợp có hoặc không của: chỉnh khoảng 56 ngày, huấn luyện lại 90 ngày, cảnh báo mức 7 kèm so bảy mô hình và shadow 28 ngày. Trên 2018 và 2019, từ mô hình khởi đầu đang dùng và từ trung bình bảy mô hình. Tác động của một phần là trung bình chênh lệch giữa có và không có phần đó qua bốn tổ hợp của hai phần kia. Kiểm tra dữ liệu không nằm trong phép này vì trên dữ liệu đúng nó không đổi dự báo.

## T3. Nếu bắt đầu bằng mô hình không phải tốt nhất thì sao?

Lần lượt bắt đầu từ từng mô hình, năm 2019: cố định có chỉnh khoảng, B, C.

★ C so với B, trung bình sáu mô hình khởi đầu **không phải** hồi quy phân vị. Báo kèm từng mô hình, năm 2018, số lần đổi, và tỷ lệ lần đổi đúng hướng khi nhìn 90 ngày tiếp theo (chỉ các lần còn đủ ngày). Các lần đổi trong cùng 14 ngày sang cùng mô hình được đếm là **một** sự kiện.

## T4. Một mô hình để càng lâu có càng kém không?

Bảy mô hình học đến hết 31/12/2016, rồi chạy liền 01/01/2017 đến 31/12/2019. Bốn cách: để nguyên; để nguyên có chỉnh khoảng; huấn luyện lại 90 ngày có chỉnh khoảng; cách cuối cộng cảnh báo mức 7. Khởi động việc chỉnh khoảng bằng dự báo cuốn chiếu từ 11/09 đến 31/12/2016.

★ Huấn luyện lại 90 ngày so với để nguyên có chỉnh khoảng, gộp 2018 và 2019, trung bình bảy mô hình.
★ C so với để nguyên có chỉnh khoảng, cùng ngày, cùng cách.

Báo từng năm để thấy tuổi mô hình có làm chênh lệch lớn dần không. Năm 2017 chỉ để tham khảo vì bộ biến và thông số được chọn trên năm này. Mô hình đầu tiên chỉ có 11 tháng dữ liệu: bất lợi này phải được nói cùng kết quả.

## T5. Mức nền 90 ngày có làm thay việc của huấn luyện lại không?

Hai mô hình định trước: hồi quy phân vị (tuyến tính) và LightGBM (cây). Hai cách đặt bài toán: như hiện nay; và dự báo thẳng nhu cầu, với `dev_lag_*` và `dev_roll_mean_7` được thay bằng chính `lag_*` và `roll_mean_7`. Hai nhịp: không huấn luyện lại, 90 ngày. Học đến hết năm trước, chấm 2018 và 2019 riêng rồi gộp. Dùng pinball **trước khi chỉnh khoảng**, để bước chỉnh không che mất khác biệt.

★ Lợi ích của huấn luyện lại khi không có mức nền, trừ lợi ích khi có mức nền; trung bình hai mô hình, gộp hai năm.

Thông số được dò cho cách đang dùng, nên cách không có mức nền bị thiệt. Vì vậy chỉ so **lợi ích của huấn luyện lại**, không kết luận cách nào dự báo tốt hơn.

## T6. Nghiên cứu này đủ sức thấy khác biệt cỡ nào?

Từ điểm từng ngày đã lưu, không huấn luyện gì thêm:

1. Với sáu cặp so đã định trước của mỗi năm: khác biệt nhỏ nhất mà 80% số lần sẽ được gọi là "rõ" (2,8 lần độ lệch chuẩn bootstrap), tính theo phần trăm pinball của A.
2. Mức kém hơn lớn nhất còn chưa bị loại trừ (đầu dưới của khoảng tin cậy). **Không** chọn ngưỡng "tương đương" sau khi đã biết kết quả.
3. Kiểm định Diebold–Mariano có hiệu chỉnh tự tương quan, đặt cạnh bootstrap, cho cùng các cặp.
4. Holm và Benjamini–Hochberg cho mọi phép so quyết định của các nghiên cứu cũ mà điểm từng ngày còn lưu; ghi rõ phép nào không tính lại được.
5. Mức cảnh báo 7 của 2018: lấy mẫu lại **sự kiện** thay vì ngày, và bỏ hẳn sự kiện tháng 4/2018.
6. Tập mô hình tốt nhất (Model Confidence Set, 90%) của bảy mô hình, từng năm.

## T7. Phải có bao nhiêu lỗi mỗi năm thì hệ thống mới đáng công?

Từ kết quả đưa lỗi vào đã có của 2018 và 2019 (ngày 15), cho 0, 1, 2, 6, 12, 24, 52 và 100 lỗi mỗi năm, từng loại lỗi: số túi lệch tránh được, số dự báo sai tránh được, và số thao tác của người ở A (kiểm tra mỗi tuần, mỗi tháng, mỗi ngày), S1, B, C. Tìm số lỗi mà thao tác của C bằng của A. Giả định tác động cộng dồn theo số lỗi; không quy ra tiền.

Theo người làm khóa luận (27/12/2026), ở bệnh viện của đề tài lỗi rất hiếm vì sổ được đối chiếu chặt. Đây là lời kể, chưa có số đếm, và phải được ghi như vậy.

## T8. Lỗi trong phần mềm được bắt ở đâu?

Một agent chỉ được đọc mô tả hệ thống, **không** được đọc mã kiểm thử, lập danh sách 24 lỗi thuộc sáu nhóm: đơn vị và phép tính; lệch ngày; biến đầu vào; mô hình sai hoặc cũ; ghi và đọc kho; cấu hình. Danh sách được khóa rồi mới cài, mỗi lỗi một bản sao mã nguồn. Đếm nơi bắt được **đầu tiên**: kiểm thử tự động, kiểm tra trong đêm, cổng huấn luyện lại, shadow, cảnh báo, chương trình kiểm chứng độc lập, hoặc không nơi nào. Lỗi không cài được thì ghi lý do, không thay bằng lỗi dễ hơn. Kết quả chỉ nói về 24 lỗi này.

## T9. Khoảng dự báo đáng tin đến đâu?

Mô tả, không kiểm định, cho A, S2, B, C, hai năm: tỷ lệ thực tế dưới từng phân vị 0,1, 0,5, 0,9; độ phủ theo quý, theo thứ, theo mức nhu cầu (ba phần bằng nhau của **trung vị dự báo**, không phải của số thật); số ngày vượt liên tiếp dài nhất.

## T10. Hồng cầu của bệnh viện: phần nào làm C tốt hơn?

Chỉ chạy ở nơi được phép và chỉ báo kết luận bằng chữ. Đã biết C tốt hơn S1 rõ, nhưng chưa tách được phần nào tạo ra. Chạy thêm S2 và B trên cùng các đêm, cùng thiết lập. Không con số nào ra khỏi `data/private_reports/`.

## T11. Phát hiện và phản ứng nhanh hơn có giúp không?

Câu hỏi của người làm khóa luận ngày 27/12/2026: vì sao có ít cảnh báo giữa hai lần huấn luyện lại, và MLOps không phải nên phản ứng nhanh hơn sao? Trung bình bảy mô hình khởi đầu, năm 2018 và 2019, chỉ để mô tả.

1. **Mức trần:** nếu biết trước tương lai và mỗi khối 28 ngày dùng mô hình tốt nhất của chính khối đó, pinball thấp hơn B bao nhiêu? Đây là phần lợi lớn nhất mà việc đổi giữa bảy mô hình có thể đem lại. Nó dùng thông tin tương lai, nên không phải một chính sách, và phải được ghi như vậy.
2. **Phản ứng nhanh:** cảnh báo 4 trong 28 ngày, so mô hình trên 14 ngày, shadow 7 ngày, hai lần so cách nhau 7 ngày; so với thiết lập đang dùng và với B.
3. **Cảnh báo thì huấn luyện lại ngay:** khi cảnh báo mức 7 mở, mô hình đang dùng được học lại đến hết ngày hôm trước và dùng ngay, rồi đếm lại 90 ngày từ đó; không so mô hình khác, không shadow; hai lần cách nhau ít nhất 28 ngày. So với B.
4. **Độ trễ:** với mỗi đợt tăng thật đã liệt kê trong `reports/thesis_study/method_review/IIIa/rises.csv` và các đợt tăng của 2019 tìm bằng đúng quy tắc đó: số ngày từ lúc bắt đầu tăng đến khi cảnh báo mở, và phần tăng đã nằm trong mức nền 90 ngày và trong bước chỉnh khoảng vào lúc đó.

## T12. Cách chọn biến có phụ thuộc quá nhiều vào năm dùng để chọn không?

Câu hỏi của người làm khóa luận ngày 27/12/2026. Đã biết: nhóm biến được chọn trên riêng năm 2017, chỉ cần pinball giảm là được thêm, không cần giảm rõ; trên 2018 chỉ một trong bảy mô hình được lợi rõ; bộ biến không bao giờ được chọn lại khi vận hành.

Tính dự báo cuốn chiếu cho **mọi** tổ hợp của sáu nhóm biến (64 tổ hợp, luôn kèm hai biến ban đầu), bảy mô hình, ba năm 2017, 2018, 2019, huấn luyện lại mỗi 30 ngày, thông số của bước 1 (thông số dùng khi chọn biến lần đầu), pinball trước khi chỉnh khoảng, như [giao thức so sánh](giao-thuc-so-sanh.md).

1. **Bảng chuyển năm:** chạy đúng quy tắc chọn cũ trên từng năm, rồi chấm bộ được chọn trên hai năm còn lại, cạnh hai mốc: chỉ hai biến ban đầu, và cả sáu nhóm.
2. ★ Bộ chọn trên 2017 so với hai biến ban đầu, chấm trên **2019**, trung bình bảy mô hình.
3. **Độ ổn định:** lấy mẫu lại các khối 14 ngày của năm 2017 1.000 lần (cùng các khối cho mọi tổ hợp và mô hình) và chọn lại mỗi lần. Báo tỷ lệ mỗi nhóm được chọn và tỷ lệ ra đúng bộ đang dùng.
4. **Cái giá của việc chọn sai:** trên 2019, chênh lệch giữa bộ đang dùng và bộ tốt nhất của chính 2019. Đây là mức trần, dùng thông tin tương lai.
5. **Có nên chọn lại biến khi vận hành không:** bộ chọn trên 2018 so với bộ chọn trên 2017, cùng chấm trên 2019. Chỉ mô tả.

6. **Nếu đưa việc chọn biến vào hệ thống thì sao?** Phát lại hai cách trên 2018 và 2019, từ bảy mô hình khởi đầu, chỉ dùng dữ liệu đến hết $T-1$ ở mỗi lần chọn:
   - **C+lịch:** ở mỗi lần huấn luyện lại 90 ngày, chạy lại quy tắc chọn trên 365 ngày ngoài mẫu gần nhất cho từng mô hình, rồi dùng bộ mới từ lần huấn luyện đó. Năm 2018 dùng 365 ngày của 2017 và phần đã qua của 2018.
   - **C+cảnh báo:** chỉ khi cảnh báo mở, bảy ứng viên được chọn lại biến như trên rồi mới so và chạy shadow. Mô hình đang dùng giữ bộ biến của nó cho đến khi bị thay.
   So từng cách với C trên cùng dự báo cuốn chiếu nhịp 30 ngày của mục này. Báo thêm số lần bộ biến đổi, số bộ bị thay rồi quay lại, và số lần huấn luyện cần thêm. Chỉ mô tả. Theo quyết định của người làm khóa luận (27/12/2026, trước khi chạy), chỉ cách **C+cảnh báo** có thể được đưa vào hệ thống, ở trạng thái tắt, và chỉ khi pinball trung bình của nó không cao hơn C ở cả hai năm và thấp hơn C ở ít nhất một năm. Nếu không thì báo cáo ghi là đã thử và không đưa vào. Đạt điều này chưa phải là bằng chứng có lợi.

## Vận hành và kiểm tra bởi agent

- **O1.** Nhật ký vận hành trên AWS đến ngày 26/01/2027: đêm đúng giờ, đêm lỗi, thời gian mỗi đêm.
- **O2.** Diễn tập trên một bản sao, không phải Production: mất kết nối kho; ngắt giữa đêm; quay về mô hình trước; tạm dừng và bật lại; khôi phục từ bản sao lưu vào kho trống; quay về bản phần mềm trước. Đo thời gian đến khi có lại dự báo đúng, mỗi việc ba lần.
- **O3.** Ba agent không biết gì về dự án tái lập kết quả chính chỉ từ hướng dẫn trong kho mã. Ba agent khác trả lời năm câu hỏi truy vết, một lần với hệ thống, một lần chỉ với tệp mà cách A để lại. Đếm câu đúng và số bước. **Agent không phải người**: kết quả nói hướng dẫn và bằng chứng có đủ hay không, không nói người mất bao lâu.

## Cách tính, ghi rõ để hai người tính ra cùng một số

Những điểm này được viết sau khi có chương trình và trước khi chạy trên 2018 hay 2019.

- **p từ bootstrap:** hai phía, $2\min(P(d^* \le 0), P(d^* \ge 0))$, cộng 1 vào tử và mẫu, không vượt quá 1. Khác biệt bằng 0 ở mọi ngày thì ghi "không có khác biệt nào xảy ra" và p = 1; phép đó vẫn được tính trong Holm.
- **T1:** xếp hạng trên 186 ô khác nhau; phân tích phương sai trên lưới cân 216 ô. Hai ô bằng điểm thì lấy ô ít việc hơn: nhịp thưa hơn, rồi mức cảnh báo cao hơn, rồi shadow ngắn hơn.
- **T3 và T6.5, sự kiện:** các lần đổi sang cùng một mô hình trong vòng 14 ngày kể từ lần đổi đầu tiên là một sự kiện. "Đúng hướng" của sự kiện là trung bình của các lần đổi trong đó.
- **T4:** một lần chạy liền ba năm, nên khối bootstrap của 2018 và 2019 được phép vắt qua ngày 01/01/2019. T1, T2, T3, T5, T11 và T12 chạy riêng từng năm, khối không vắt qua hai năm.
- **T6.3:** phương sai dài hạn với trọng số Bartlett, độ trễ 13 ngày (độ dài khối trừ 1).
- **T6.4:** gồm sáu cặp chính sách của mỗi năm và mọi phép so quyết định cũ còn điểm từng ngày.
- **T6.5:** tính cho shadow 14 ngày, là lần dùng để chọn mức 7, và cho shadow 28 ngày, là thiết lập đang dùng.
- **T7:** số lần xác nhận khi dữ liệu đúng của A không đổi theo lịch kiểm tra; số lần kiểm tra định kỳ thì đổi.
- **T9:** ba nhóm nhu cầu chia theo trung vị dự báo; bằng nhau thì theo ngày.
- **T11.1:** khối 28 ngày có chấm, kể cả khối cuối không đủ 28 ngày. **T11.4:** mức nền và bước chỉnh khoảng được so với ngày đầu của đợt tăng.
- **T12:** lần huấn luyện đầu tiên không tính là một lần chọn lại. Khi cảnh báo mở, mô hình đang dùng giữ bộ biến của nó trong phép so; ứng viên cùng loại mô hình nhưng khác bộ biến là một ứng viên hợp lệ. Bộ biến cùng nhóm được viết theo một thứ tự cố định.

## Điều phải nói khi báo cáo

- Vòng này được viết sau khi biết kết quả chính của 2018 và 2019, và sau khi đo trên 2018 rằng dự báo của mô hình cây đổi nhiều hơn mô hình tuyến tính khi huấn luyện lại (`~/thesis-runs/model_reaction_2018`).
- Cách đang dùng được chọn trên 2018, nên T1 trên 2018 thiên vị cho nó.
- "Chưa đủ bằng chứng" không phải là "đã chứng minh không có lợi".

## Thay đổi

(chưa có)
