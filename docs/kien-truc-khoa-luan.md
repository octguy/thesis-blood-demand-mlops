# Kiến trúc của Bloodcast, đi từ bài toán

> **Thử nghiệm (từ 01/01/2027).** Hệ thống chính của khóa luận là bản đang chạy trên AWS (`configs/public/ops_zenodo_prod2019.yaml`, mô tả ở Chương 5 và 6). Thiết kế trong tài liệu này được xây và đo như một thử nghiệm mở rộng, trình bày ở Mục 7.6, và không được đưa lên AWS.

**Đã duyệt ngày 31/12/2026.** Tài liệu này bắt đầu từ điều khóa luận cần chứng minh, rồi mới xét phần code nào dùng lại được.
Chỗ nào code khác với thiết kế ở đây thì sửa code.

## 1. Luận điểm

> Mức tự động hóa của một hệ thống MLOps nên là lựa chọn của người vận hành, ghi trong cấu hình. Bloodcast thực hiện được từ mức đơn giản
> nhất đến mức đầy đủ trong cùng một quy trình, và khóa luận đánh giá mỗi mức thay đổi được gì trên những chuỗi đã thử.

Khóa luận nghiên cứu và trình bày một hệ thống MLOps, với dự báo nhu cầu tiểu cầu làm ứng dụng minh họa. Vì vậy khóa luận đánh giá và kết luận, không khuyên nên
vận hành ở mức nào: một chuỗi của một bệnh viện quá hẹp để rút ra điều đó. AWS chạy mức C vì đây là mức dùng đủ mọi phần của hệ thống.

Ba câu hỏi nghiên cứu đi theo luận điểm:

1. Một quy trình điều khiển bằng cấu hình có chạy được bảy mô hình, ba tầm dự báo và hai cách cập nhật, mà mọi dự báo vẫn dựng lại được và mọi thay đổi vẫn quay lui được không?
2. Trên tiểu cầu, mỗi mức tự động hóa thêm được gì?
3. Trên những chuỗi có quy luật thay đổi, kết quả của các mức khác gì so với trên tiểu cầu?

## 2. Từ nhu cầu đến thiết kế

| Nhu cầu | Quyết định thiết kế | Bằng chứng |
|---|---|---|
| Một số nhập sai làm hỏng dự báo của nhiều ngày sau | Kiểm tra số liệu trước khi dự báo; nghi ngờ thì dừng và hỏi người | Đã có: dự báo bị lệch giảm từ 304 xuống 90 (2018) và từ 228 xuống 0 (2019), so với kiểm tra mỗi tuần, nếu có người trả lời ngay trong tối |
| Người chuẩn bị túi cần biết mức dự phòng, không chỉ một con số | Đưa ra khoảng 80 %, chỉnh mỗi đêm theo sai số gần đây | Đã có: độ phủ năm 2019 tăng từ 72,3 % lên 79,7 %, khoảng rộng thêm 8,8 túi. Sai số pinball chưa đủ bằng chứng |
| Ngày mai, tuần tới và tháng tới phục vụ ba quyết định khác nhau | Ba tầm, mỗi tầm một mô hình, đi chung một vòng đời | Có một phần: mô hình riêng cho 30 ngày chưa hơn rõ cách lấy trung bình cùng thứ (208,9 so với 210,7 túi). Chưa đo trong vòng lặp hằng đêm |
| Quy luật nhu cầu có thể đổi mà không ai báo trước | Tự phát hiện từ sai số, xử lý từ cách rẻ đến cách đắt (mục 4) | **Chưa có** với cách phát hiện mới |
| Người chịu trách nhiệm phải hiểu và đảo ngược được quyết định của máy | Cấu hình do người ghi; mọi thay đổi có lý do, có cổng kiểm tra và lệnh quay lui | Đã có ở kiểm thử |
| Khi có tranh cãi phải trả lời được "hôm đó vì sao ra số này" | Lưu phiên bản số liệu, code, cấu hình và mô hình của từng đêm | Đã có với thiết kế trước. Bản mới đã kiểm trên dữ liệu giả lập |

## 3. Năm khối

1. **Cấu hình.** Người vận hành ghi: học từ dữ liệu nào, bắt đầu bằng mô hình nào, dự báo tầm nào, tự động đến mức nào.
2. **Cửa số liệu.** Nhận, kiểm tra, hỏi người, lưu phiên bản. Không số nào đi tắt qua khối này.
3. **Dự báo.** Ba tầm dùng chung đầu vào, chung cách huấn luyện và chung cách chỉnh khoảng. Thêm một mô hình hay một tầm là thêm vài dòng cấu hình.
4. **Vòng đời mô hình.** Phát hiện, cập nhật, kiểm tra, thay, quay lui.
5. **Hồ sơ và con người.** Mọi khối đều ghi vào một hồ sơ chung. Trang dự báo, bảng giám sát và tin báo chỉ đọc từ đó.

Prefect, MLflow, DVC, Streamlit, Grafana và AWS là công cụ thực hiện năm khối này. Chương 6 nên trình bày các khối trước, công cụ sau.

## 4. Vòng đời mô hình: thử cách rẻ trước

| Bước | Hệ thống hỏi | Hành động |
|---|---|---|
| 1. Phát hiện | Sai số còn phụ thuộc vào mức chung, thứ, nhu cầu gần đây hay thời tiết không? Sai số có tăng không? | Ghi tên nguyên nhân |
| 2. Cập nhật | Cùng mô hình đó, học thêm số mới thì có hết sai không? | Mô hình tuyến tính học lại, mô hình cây tinh chỉnh |
| 3. Kiểm tra | Trên 28 ngày cả hai chưa học, bản mới có tốt hơn không? | Tốt hơn thì dùng |
| 4. Đổi mô hình | Cập nhật không qua cổng, hoặc dùng rồi mà sai số vẫn cao? | So bảy mô hình, bản tốt nhất chạy song song 28 kỳ rồi mới được thay |

Lịch 90 ngày vẫn giữ như bảo dưỡng định kỳ. Nếu bản cập nhật theo lịch không qua cổng thì chỉ giữ bản cũ, không mở lượt so sánh, để tránh đổi mô hình vì nhiễu.

**Vì sao cả ba tầm cập nhật theo tín hiệu của ngày mai?** Dự báo ngày mai được chấm ngay hôm sau. Dự báo 30 ngày phải đợi 30 ngày mới biết đúng sai.
Tầm ngắn vì vậy là chỗ thấy thay đổi sớm nhất.

**Code hiện khác ở đâu.** Cập nhật và đổi mô hình đang do hai tín hiệu không liên quan nhau khởi động: sai số còn phụ thuộc vào đặc trưng thì cập nhật, còn
7 trong 28 ngày vượt cận trên thì so bảy mô hình. Tầm 7 và 30 ngày lại có tín hiệu đổi thứ ba. Người đọc sẽ hỏi vì sao có ba bộ luật, và câu trả lời
duy nhất hiện nay là code được viết dần như vậy.

## 5. Năm mức tự động hóa, áp dụng cho cả ba tầm

| Mức | Thêm gì so với mức trước |
|---|---|
| A | Mô hình cố định, người kiểm tra số liệu mỗi tuần |
| S1 | Kiểm tra số liệu mỗi tối |
| S2 | Chỉnh khoảng dự báo |
| B | Cập nhật theo lịch |
| C | Tự phát hiện, cập nhật và đổi mô hình (mục 4) |

Mọi mức bắt đầu bằng cùng một mô hình, do hệ thống chọn trên 365 ngày trước năm được chấm. Bản trước chọn mô hình khởi đầu bằng chính điểm của năm 2018,
nên kết quả năm 2018 khi đó lạc quan hơn thực tế.

## 6. Thí nghiệm mà khóa luận cần

| Thí nghiệm | Trả lời | Tình trạng |
|---|---|---|
| Năm mức trên tiểu cầu, năm 2018 và 2019, cả ba tầm | Câu 2 | **Phải chạy** |
| Năm mức trên xe buýt, tàu và điện, 2018–2022 | Câu 3 | **Phải chạy lại mức C.** Kết quả hiện có dùng cách phát hiện cũ, không nói gì về cách mới. Dữ liệu đã xem trước nên phải ghi là thăm dò |
| Cùng phép thử trên hồng cầu, chạy nội bộ | Câu 3 | **Phải chạy**, chỉ nêu bằng lời |
| Dựng lại dự báo và kiểm chứng độc lập trên các lượt chạy trên | Câu 1 | Chạy kèm |
| Đưa lỗi vào số liệu | Câu 2 | Dùng lại, vì bước kiểm tra không đổi. Ghi rõ là đo với mô hình khởi đầu cũ |
| Cửa sổ học; học lại hay tinh chỉnh; vai trò của mức nền | Lý do chọn các giá trị trong cấu hình | Dùng lại |

**Bỏ:** phép so thiết kế mới với thiết kế cũ. Đó là câu hỏi của người viết code. Không câu hỏi nghiên cứu nào cần nó.

Nếu mức C không hơn B trên tiểu cầu thì luận điểm vẫn đứng vững: kết quả đó nói rằng chuỗi này không cần mức C. Phép thử có thể làm yếu luận điểm là các chuỗi
có quy luật thay đổi. Nếu ở đó mức C mới cũng không hơn, khóa luận nói đúng như vậy: hệ thống *vận hành được* mức C, và chưa có bằng chứng mức này giảm sai số.

## 7. Code: giữ gì, sửa gì

| | Phần |
|---|---|
| **Giữ** | Cửa số liệu, hồ sơ từng đêm, bảy mô hình, mức nền 90 ngày, chỉnh khoảng, ba tầm, cổng kiểm tra, quay lui, trang dự báo, chương trình kiểm chứng |
| **Sửa** | Nối ba bộ luật thành một vòng đời (mục 4) |
| **Sửa** | Cho mức S2 và B chạy được ba tầm; hiện chỉ mức C chạy được |
| **Sửa** | Cho phép thử trên xe buýt, tàu và điện dùng cách phát hiện mới |
| **Không đưa vào khóa luận** | Đường ra quyết định cũ, lệnh ứng viên của Prefect, lịch dọn trace |

## 8. Chương nào phải viết lại

| Chương | Thay đổi |
|---|---|
| 1 | Luận điểm và ba câu hỏi ở mục 1 |
| 5 | Phần cập nhật mô hình viết theo mục 4; ba tầm là phần chính, không còn là phần mở rộng |
| 6 | Đi từ nhu cầu, đến năm khối, đến công cụ. Một kiến trúc, hai nơi triển khai |
| 7 | Kết quả năm mức và ba tầm. Bỏ câu "hiện chưa được đưa vào hệ thống" về phát hiện từ sai số, và quyết định "giữ cách tính đơn giản" cho kỳ 30 ngày nếu số mới không ủng hộ |
| 8 và tóm tắt | Kết luận hệ thống làm được gì, mỗi mức thay đổi được gì trên các chuỗi đã thử, và giới hạn. Bỏ khuyến nghị S1 |

Chương 2, 3 và 4 gần như giữ nguyên.
