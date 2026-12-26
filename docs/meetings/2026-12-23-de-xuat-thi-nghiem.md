# Đề xuất thí nghiệm: MLOps cải thiện được gì so với ML truyền thống?

**Đề xuất ngày 23/12/2026 · Viết lại ngày 24/12/2026 · Xin ý kiến giảng viên hướng dẫn**

Đây là bản kế hoạch. Thiết kế này chưa được xây và chưa được chạy.

| Câu hỏi của giảng viên | Trả lời được đến đâu |
|---|---|
| 1. Người dùng biết dự báo đáng tin đến mức nào bằng cách nào? | Đã có số liệu. Còn thiếu ý kiến của bệnh viện về mức sai chấp nhận được. |
| 2. MLOps cải thiện được gì so với ML truyền thống? | Mới có một nửa. Sai số dự báo gần như nhau; phần vận hành chưa đo. |
| 3. Các chính sách và ngưỡng có căn cứ hay chỉ là số tự đặt? | Nhiều ngưỡng chưa có căn cứ. Kế hoạch dưới đây nêu cách kiểm tra. |

## Vấn đề và giải pháp

Một mô hình dự báo tốt lúc huấn luyện chưa đủ để dùng hằng ngày. Dữ liệu có thể sai hoặc đến muộn, nhu cầu thay đổi, mô hình có thể kém đi, và lượt chạy có thể hỏng. Với quy trình ML truyền thống, các vấn đề này chỉ được xử lý khi có người phát hiện.

| Vấn đề | Giải pháp | Cách kiểm tra |
|---|---|---|
| Nhu cầu thay đổi, mô hình cũ dần | Huấn luyện lại theo lịch | So chính sách B với A |
| Mô hình đang dùng kém đi, hoặc có loại khác tốt hơn | Cảnh báo, so mọi mô hình trong danh sách, quality gate và shadow | So chính sách C với B; đưa vào mô hình cố ý làm kém |
| Dữ liệu sai hoặc thiếu | Kiểm tra đầu vào, lưu mỗi đêm một phiên bản DVC | Năm lỗi được đưa vào có chủ đích |
| Lượt chạy hỏng, không có dự báo đúng | Tự thử lại và chạy bù | Thời gian khôi phục, thao tác thủ công |
| Người dùng không biết nên tin đến đâu | Khoảng dự báo và kết quả gần đây | Số ngày nằm trong và cao hơn khoảng |

**Hạn chế đã biết:** hệ thống hiện chưa chặn được số gõ sai nhưng đúng định dạng, ví dụ thừa một số 0. Trang nhập tay có hỏi lại khi số khác thường, nhưng trang này mặc định tắt.

## Phương pháp

Nhóm phát lại dữ liệu cũ theo từng ngày. Mỗi quy trình chỉ thấy những gì đã biết vào ngày đó. Mỗi bước thêm một cải tiến và so với bước ngay trước.

### Mỗi năm một nhiệm vụ

| Bước | Học từ | Chấm trên |
|---|---|---|
| 1. Chọn biến cho từng mô hình | 2016 | 2017 |
| 2. Chấm mọi mô hình, chọn mô hình khởi đầu | 2016–2017 | 2018 |
| 3. Chọn nhịp huấn luyện lại và các ngưỡng | 2016–2017, rồi cuốn chiếu | 2018 |
| **4. So sánh cuối cùng, mọi thứ đã khóa** | Mọi dữ liệu trước từng ngày | **2019** |

1. **Biến:** bắt đầu từ bộ biến ban đầu, thêm từng biến và chỉ giữ biến có lợi cho mô hình đó.
2. **Mô hình:** mọi mô hình được dò thông số như nhau và huấn luyện lại mỗi 30 ngày trong bước này. Trước đây chỉ Ridge được dò.
3. **Nhịp huấn luyện lại:** thử 1, 3, 7, 30, 90 ngày và không huấn luyện lại. Chọn một nhịp và dùng cho toàn bộ phần sau.
4. **So sánh cuối:** chạy một lần theo quy tắc đã khóa. Giữ nguyên bản lưu của lần chạy 2019 cũ và nêu lý do chạy lại.

### Danh sách mô hình

**Mọi mô hình đều vào danh sách, không loại mô hình nào trước:** Ridge, Lasso, ElasticNet, hồi quy phân vị, HistGBDT, XGBoost và LightGBM. Trung bình 7 ngày cũng được chấm để làm mốc.

- Năm 2018, mọi mô hình được chấm để chọn mô hình khởi đầu chung của ba chính sách: mô hình có pinball thấp nhất.
- Khi vận hành, **chỉ mô hình đang dùng dự báo mỗi ngày**. Các mô hình khác chỉ chạy khi cảnh báo mở bước đề xuất. Khi đó cả danh sách được kiểm tra trên những ngày gần đây chưa dùng để huấn luyện, nên không mô hình nào bị bỏ qua.

Ridge, Lasso và ElasticNet có thể cho kết quả gần như nhau: năm 2018, sai số 28 ngày của chúng tương quan khoảng 1,0. Đổi giữa ba mô hình này có thể không thay đổi gì đáng kể.

### Quy tắc chọn

- **Pinball quyết định.** MAE và bias dùng để giải thích. Nhờ vậy không thể chọn chỉ số nào có lợi cho mình sau khi xem kết quả.
- **Có lợi** nghĩa là khoảng tin cậy 95% của mức giảm pinball không chứa 0. Riêng việc hiệu chỉnh khoảng xét theo độ phủ, vì nó được đặt ra để giữ độ phủ gần 80%.
- **Nếu các nhịp gần như nhau,** chọn nhịp thưa nhất mà không kém rõ ràng so với nhịp tốt nhất. Theo kết quả 2018 đã có, chưa phân biệt được 1, 7, 30 và 90 ngày; nhịp 3 ngày chưa thử.
- **Không có lợi thì bỏ,** nhưng vẫn ghi lại đã thử gì và kết quả ra sao.

### Ghi lại mọi lần thử

MLflow lưu phiên bản dữ liệu DVC, commit, thông số và điểm của mọi lần chạy, kể cả ý tưởng không thành công. Chương trình tạo ra kết quả; notebook giải thích kết quả.

## Câu hỏi 1: Người dùng tin dự báo đến mức nào?

Màn hình hiện ba thông tin, tính bằng đơn vị máu và số ngày:

| Thông tin | Trả lời câu hỏi | Kết quả năm 2019 |
|---|---|---|
| Khoảng dự báo của ngày mai | Cần chuẩn bị cho mức nào? | Nhu cầu nằm trong khoảng ở 79% số ngày, mục tiêu là 80% |
| Mức lệch trung bình | Thường sai bao nhiêu? | 15 đơn vị mỗi ngày |
| Số ngày nhu cầu cao hơn khoảng | Bao lâu thì có thể thiếu? | 42 trên 364 ngày, cao hơn nhiều nhất 80 đơn vị |

Các số này cho biết hệ thống **thường** sai bao nhiêu. Chúng không cho biết dự báo ngày mai có đúng hay không: khoảng hẹp, hoặc 28 ngày vừa qua tốt, gần như không liên quan đến mức sai của ngày kế tiếp. Vì vậy màn hình không nên hiện điểm tin cậy hay nhãn "Độ tin cậy ổn định".

**Cần hỏi bệnh viện:** lệch 15 đơn vị trong một ngày bình thường có làm thay đổi lượng máu cần chuẩn bị không?

## Câu hỏi 2: MLOps cải thiện được gì?

### Ba chính sách

Cả ba bắt đầu với cùng mô hình, nhận cùng dữ liệu vào cùng ngày.

| Chính sách | Thêm gì so với dòng trên |
|---|---|
| **A. ML truyền thống** | Huấn luyện một lần, không huấn luyện lại, không tự chỉnh khoảng dự báo. Một người kiểm tra mỗi tuần theo danh sách viết sẵn |
| **B. MLOps theo lịch** | Huấn luyện lại cùng mô hình theo nhịp đã chọn; tự kiểm tra dữ liệu, lưu phiên bản, chạy bù và chỉnh khoảng dự báo mỗi đêm |
| **C. MLOps đầy đủ** | Có cảnh báo. Khi cảnh báo mở, so cả danh sách mô hình và đề xuất mô hình thay thế |

- B so với A cho biết giá trị của **huấn luyện lại và các phần tự động đi kèm**. Để tách riêng phần huấn luyện lại, báo thêm pinball trước khi chỉnh khoảng.
- C so với B cho biết giá trị của **cảnh báo và đổi mô hình**.
- C so với A là kết quả chính.
- Trung bình 7 ngày được đặt bên cạnh làm mốc đơn giản.

### Khi cảnh báo mở ở chính sách C

1. Hệ thống huấn luyện lại mọi mô hình trong danh sách và so với mô hình đang dùng trên những ngày gần đây chưa dùng để huấn luyện.
2. Mô hình tốt nhất chỉ được đề xuất nếu có sai số thấp hơn mô hình đang dùng.
3. Mô hình được đề xuất qua quality gate, rồi chạy song song (shadow) trước khi thay.
4. MLflow ghi lại cảnh báo, phiên bản dữ liệu, điểm của mọi mô hình và quyết định cuối cùng.

Cảnh báo chỉ mở một cuộc so sánh, không tự thay mô hình. Khi sai số tăng, thường mọi mô hình cùng kém đi. Lịch huấn luyện lại vẫn chạy như ở B trong lúc shadow.

Nhóm chọn cách theo cảnh báo thay vì so cả danh sách liên tục vì đơn giản hơn. Phép thử nhanh năm 2018 cho hai cách kết quả gần nhau ([hồ sơ các phép thử](../luu-tru/kiem-ke-so-lieu.md)).

| Phần | Đã có | Cần thêm |
|---|---|---|
| Phiên bản dữ liệu | Mỗi đêm một phiên bản DVC, có ghi trong MLflow của đêm đó | Ghi phiên bản DVC vào từng mô hình |
| Nhập số liệu mới | Trang nhập hoặc sửa từng ngày, có đăng nhập và nhật ký | Nhập nhiều ngày một lần |
| Đổi mô hình | Kỹ sư đề xuất từng mô hình | Tự so cả danh sách khi có cảnh báo |

Nếu dùng dữ liệu bệnh viện, số liệu và kết quả chỉ nằm trong MLflow riêng, không đưa lên trang công khai.

### Bảy chỉ số

| Nhóm | Chỉ số | Cách đo |
|---|---|---|
| Dự báo | **Pinball** (chính) | Sai số của cả khoảng và dự báo chính |
| Dự báo | MAE | Mức lệch trung bình, đơn vị/ngày |
| Dự báo | Bias | Dự báo trừ thực tế; số âm là dự báo thấp |
| Vận hành | Lỗi dữ liệu bị chặn | Đưa cùng năm lỗi vào mỗi quy trình, đếm số lỗi bị chặn trước khi ra dự báo |
| Vận hành | Thời gian khôi phục | Gây cùng sự cố, đếm số ngày đến khi dự báo đúng trở lại |
| Vận hành | Thao tác thủ công | Đếm số bước người phải làm trong cùng một năm |
| Chi phí | Chi phí chạy | Số lần huấn luyện và thời gian máy tính mỗi năm, đo trên cùng một máy |

Thời gian khôi phục của ML truyền thống phụ thuộc vào việc bao lâu có người kiểm tra. Ngoài mức mỗi tuần, nhóm tính thêm mức mỗi ngày và mỗi tháng để thấy kết luận có đổi không.

Chi phí chạy cho biết phải trả gì để có các cải thiện ở trên. MLOps đầy đủ có thể tốn hơn, vì mỗi cảnh báo huấn luyện lại mọi loại mô hình. Chi phí được báo cạnh lợi ích, không gộp thành một điểm. Công xây dựng và bảo trì hệ thống được nêu riêng, không tính vào chỉ số này.

Báo thêm số lần đổi loại mô hình và số lần mô hình mới vẫn tốt hơn sau 90 ngày. Khả năng tái lập dự báo cũ được báo riêng, vì ML truyền thống chưa có số để so.

### Kết quả đã có

Các số này đến từ **hệ thống cũ**: MLOps khi đó huấn luyện lại theo cả lịch 90 ngày lẫn cảnh báo, và chỉ dùng Ridge. Dòng "không huấn luyện lại" vẫn được chỉnh khoảng mỗi đêm, nên chưa phải chính sách A; không chỉnh khoảng thì pinball là 4,004 (2018) và 5,136 (2019). Đây không phải kết quả của thiết kế mới.

| Phương án | Pinball 2018 | Pinball 2019 | MAE 2018 | MAE 2019 | Bias 2018 | Bias 2019 |
|---|---:|---:|---:|---:|---:|---:|
| Không huấn luyện lại | 4,022 | 5,087 | 12,34 | 15,54 | −2,85 | −5,37 |
| Lịch 90 ngày, có gate và shadow | 3,984 | 5,054 | 12,36 | 15,35 | −2,85 | −4,64 |
| MLOps cũ | 3,976 | 5,057 | 12,36 | 15,32 | −2,80 | −3,90 |
| Trung bình 7 ngày | 4,228 | 5,423 | 13,17 | 15,95 | −0,34 | −0,50 |

- **Pinball và MAE gần như nhau.** Pinball của MLOps cũ thấp hơn không huấn luyện lại 0,046 năm 2018, vừa đủ rõ về thống kê, và 0,030 năm 2019, chưa rõ.
- **Năm 2019, MLOps cũ ít dự báo thấp hơn nhu cầu.** Năm 2018 không thấy điều này, và nhóm chỉ xét bias sau khi đã xem kết quả, nên đây là kết quả thăm dò.
- **Phần vận hành chưa được đo.**

## Câu hỏi 3: Các ngưỡng có căn cứ không?

Nhóm đã [liệt kê 43 giá trị tự chọn](../luu-tru/kiem-ke-so-lieu.md). Trong 37 giá trị không thuộc phần vận hành, 14 giá trị vẫn chưa từng được so với cách khác. Mỗi giá trị quan trọng được so với việc **không có nó**, rồi với mức chặt hơn và lỏng hơn, trên năm 2018:

| Giá trị | Căn cứ hiện có | Cần thử |
|---|---|---|
| Cảnh báo khi 6 trong 28 ngày vượt khoảng | Ít báo động giả hơn mức 4: khoảng 2,4–2,7 so với 7,1–8,0 lần mỗi năm. Số cũ trong khóa luận (2,1 và 6,4) không tái lập được | Không cảnh báo; mức 4, 5, 7, 8. **Làm trước**, vì cảnh báo mở mọi việc đổi mô hình |
| Nhịp huấn luyện lại | Các nhịp đã thử chưa phân biệt được | 1, 3, 7, 30, 90 ngày; không huấn luyện lại |
| Quality gate: kém tối đa 5% trên 28 ngày | Chưa loại ứng viên Ridge nào | Không có gate; đưa vào mô hình cố ý làm kém |
| Shadow 14 ngày | Với mô hình cũ chỉ chọn đúng 47%, gần như tung đồng xu | Không có shadow; 28 và 42 ngày |
| Mức thắng tối thiểu để đổi mô hình | Chưa có | Từ 0% trở lên |
| Khoảng tính từ 365 ngày sai số gần nhất | Tốt hơn dùng toàn bộ lịch sử (thăm dò 2018) | Xác nhận lại với mô hình được chọn |

Mỗi giá trị nhận một kết luận: **giữ** (có lợi), **lựa chọn thực dụng** (các mức gần nhau cho kết quả như nhau), **bỏ** (không có lợi và không có lý do khác) hoặc **chưa được thử**.

Gate và shadow được đặt ra để chặn mô hình kém. Với chúng, "có lợi" là chặn được nhiều mô hình kém hơn so với không kiểm tra, kèm số mô hình tốt bị từ chối nhầm.

## Bốn điểm xin ý kiến

| Cần quyết định | Đề xuất của nhóm |
|---|---|
| 1. ML truyền thống gồm những gì? | Như chính sách A |
| 2. Dùng lỗi dữ liệu nào để thử? | Thiếu ngày, trùng ngày, số âm, gõ thừa một số 0, ghi 0 thay vì để trống |
| 3. Quy tắc chọn ở trên có hợp lý không? | Pinball quyết định; gần như nhau thì chọn cách ít việc hơn |
| 4. Có được chạy lại năm 2019? | Có, theo quy tắc khóa trước và nói rõ nhóm đã từng xem năm này |

## Giới hạn

- Nhóm đã xem kết quả của cả năm 2018 và 2019. Chạy lại đúng quy tắc vẫn không thành kiểm tra độc lập; muốn vậy cần dữ liệu chưa ai xem.
- Bước chọn biến chỉ học từ một năm (2016), nên mỗi dịp lễ mới xuất hiện một lần.
- Mỗi năm chỉ có vài lần cảnh báo, nên có thể không đủ để kết luận về việc đổi mô hình.
- ML truyền thống là quy trình do nhóm mô tả, không phải quan sát tại bệnh viện.
- Dữ liệu của một bệnh viện ở Nam Ninh, Trung Quốc; không suy ra được cho bệnh viện khác.
- Năm 2019, lượt chạy cũ bằng gradient boosting có pinball 4,840, hệ thống Ridge là 5,064 trên cùng 363 ngày. Chênh lệch chưa rõ về thống kê và hai lượt khác cả chính sách.

## Nghiên cứu tham khảo

- [Motamedi và cộng sự (2024)](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0297391) ghi nhận MAE của Lasso lần lượt là 4,88, 5,15, 5,12 và 5,13 khi huấn luyện lại mỗi 1, 7, 30 và 90 ngày với hai năm dữ liệu tiểu cầu. (Sửa 24/12: bản trước bỏ sót mức 1 ngày.)
- [Poenaru-Olaru và cộng sự (2025)](https://doi.org/10.1109/ISSRE66568.2025.00047) ghi nhận số lần huấn luyện lại giảm 50–67% khi dựa vào thay đổi phân phối dữ liệu. Tác động lên độ chính xác tùy chuỗi.
- [Critchfield và cộng sự (1985)](https://pubmed.ncbi.nlm.nih.gov/4061386/) (chỉ đọc tóm tắt) đánh giá cả độ chính xác của dự báo tiểu cầu tự động, công của nhân viên và tỷ lệ tiểu cầu hết hạn.
