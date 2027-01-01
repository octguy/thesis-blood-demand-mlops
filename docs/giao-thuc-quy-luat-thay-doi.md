# Giao thức: MLOps có ích khi quy luật nhu cầu thay đổi không báo trước?

**Viết và khóa ngày 30/12/2026, trước khi tải số liệu và trước khi có bất kỳ dự báo hay điểm nào.** Kết quả được báo cáo đủ, kể cả khi bất lợi.

## Câu hỏi và cách chọn dữ liệu

Trên tiểu cầu, mức nền 90 ngày đã theo kịp thay đổi của mức chung, nên học lại và đổi mô hình chưa cho lợi ích rõ. Trên doanh số M5 (70 chuỗi, khảo sát ngày 29/12/2026), học lại mỗi 28 ngày chỉ giảm WAPE 0,04–0,11 điểm phần trăm. Giả thuyết: MLOps có ích rõ khi **quan hệ** giữa đặc trưng và nhu cầu thay đổi, không chỉ mức chung.

Dữ liệu được chọn theo tiêu chí, không theo điểm số: công khai, hằng ngày, đủ các năm 2013–2022, và có lý do bên ngoài để biết nhịp tuần đã đổi (đại dịch 2020 và làm việc từ xa). Ba chuỗi: lượt đi **xe buýt** và **tàu** của CTA (Chicago Data Portal, 6iiy-9s97), nhu cầu **điện** của Anh (NESO, tổng ngày của ND). Vì chọn chuỗi đã biết có thay đổi lớn, kết quả cho biết MLOps có ích trong điều kiện nào, không ước lượng lợi ích trung bình ở mọi nơi.

## Thiết lập, giữ nguyên từ Production

- Bảy mô hình, thông số và biến như `reports/thesis_study/2_selected_models.yaml`, bỏ ba biến thời tiết vì các nguồn này không có. Ngày lễ: Illinois (liên bang Hoa Kỳ) và nước Anh. Không dò lại thông số nào.
- Dự báo một ngày, chỉ dùng số đến hôm trước. Lịch sử từ 01/01/2013. Mô hình khởi đầu: pinball thấp nhất năm 2017, học lại mỗi 90 ngày.
- Chấm liên tục 01/01/2018–31/12/2022: hai năm trước thay đổi, ba năm sau.
- Mức của cảnh báo, so mô hình, chạy song song, chỉnh khoảng: 7/28, 28, 28, 0 %, 56 ngày, nhịp 90 ngày. Bỏ cổng chặn bản học lại vì ngưỡng của nó tính bằng túi tiểu cầu.

| Cách | Nội dung |
|---|---|
| M-năm | Thủ công: ngày 01/01 mỗi năm, người phụ trách chọn lại mô hình tốt nhất của năm trước trong bảy mô hình rồi học lại. Khoảng dự báo gốc |
| M-nửa-năm | Thủ công: học lại cùng mô hình mỗi 182 ngày. Khoảng gốc |
| M-phản-ứng | Thủ công: như M-năm, thêm: cuối mỗi tháng xem sai số tuyệt đối trung bình 28 ngày; nếu vượt 1,5 lần mức của năm trước đó thì 14 ngày sau học lại. Sau đó chờ ít nhất 90 ngày |
| S2 | Mô hình cố định, chỉnh khoảng mỗi đêm |
| B | S2 và học lại mỗi 90 ngày |
| C | B, cảnh báo, so bảy mô hình, chạy song song, tự thay |

Cả ba cách thủ công dùng cùng dữ liệu sạch, cùng biến và mức nền 90 ngày tự cập nhật mỗi đêm. Như vậy đối chứng mạnh hơn một quy trình thủ công thật.

## Cách kết luận

- Thước đo chính: pinball trung bình của ba phân vị trên khoảng người dùng thấy, cả năm năm. Phụ: MAE, độ phủ 80 %.
- Phép chính: C so với **từng** cách thủ công, trên từng chuỗi, tổng 9 phép. Lấy mẫu lại theo khối 28 ngày, 10.000 lần, hạt giống 42; kiểm tra lại với khối 14 và 90 ngày. "Rõ" khi khoảng 95 % không chứa 0 với cả ba độ dài khối và p Holm (9 phép) dưới 0,05.
- MLOps được coi là **có ích rõ** trên một chuỗi khi C hơn rõ cả ba cách thủ công.
- Báo cáo thêm, chỉ mô tả: từng năm; S2 so với M-năm, B so với S2, C so với B để biết phần nào tạo ra lợi ích; C khi LightGBM được tinh chỉnh.
- Sửa lỗi chương trình sau khi thấy điểm phải ghi lại ở cuối tệp này, kèm kết quả trước và sau.

## Làm rõ trước khi có điểm nào (30/12/2026)

- **Thang đo.** Các mức phạt được chọn khi nhu cầu trung bình khoảng 65 túi. Mỗi chuỗi được nhân với một hằng số để trung bình 2013–2016 bằng 65,33 (trung bình tiểu cầu 2016–2018). Không dùng số từ năm 2017 trở đi để đặt hằng số. Pinball và MAE được báo cáo theo phần trăm của mức 65,33.
- **Ngày lễ.** Ngày lễ liên bang Hoa Kỳ (kể cả Juneteenth từ 2021) và bank holiday của Anh và xứ Wales, gồm các ngày đổi năm 2020 và 2022. Mỗi ngày là một đợt nghỉ một ngày.
- **Lấy mẫu lại** theo khối vòng tròn trên toàn bộ năm năm, vì thay đổi kéo dài qua ranh giới năm.
- **Điện của Anh:** tổng ND của mọi nửa giờ trong ngày, chia cho số nửa giờ rồi nhân 48, để ngày đổi giờ so được với ngày khác.

## Thêm sau khi đã thấy điểm (30/12/2026)

- Lượt chạy đầu cho kết quả ở `reports/thesis_study/exploratory/changed_pattern/`. Không số nào của chín phép chính thay đổi sau đó.
- Thêm ba mốc không dùng mô hình (cùng thứ tuần trước, trung bình bốn tuần cùng thứ, trung bình 7 ngày), khoảng lấy từ 56 sai số gần nhất. Lý do: hội đồng có thể hỏi cách đơn giản có đủ không. Các phép so này chỉ mô tả.
- Theo yêu cầu của lượt kiểm tra độc lập, thêm ba đối chứng thủ công mạnh hơn: chọn lại mô hình mỗi quý theo 90 ngày trước, có và không có chỉnh khoảng mỗi đêm; và M-năm có chỉnh khoảng. Cũng thêm cách C với LightGBM được tinh chỉnh, đã nêu trong kế hoạch nhưng thiếu ở lượt đầu.
- Về thời điểm khóa: hai commit của kế hoạch có trước điểm số sớm nhất còn lưu. Tệp `cta.csv` có thời điểm tạo sớm hơn commit đầu 40 giây vì lượt tải đầu chỉ nhận được một thông báo lỗi 9 dòng; tệp số liệu thật được tải sau commit.
