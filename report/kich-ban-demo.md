# Kịch bản demo (khoảng 3 phút, ở slide 8)

Demo kể lại ba chuyện đã có trên slide: một dự báo, một đêm thiếu số, một lần thay mô hình. Mọi con số dưới đây đã được đối chiếu với trang dự báo chạy trên kho của cả năm 2019.

## Chuẩn bị trước ngày bảo vệ

1. Chạy bản tại máy: `./demo up`, đợi hết năm 2019 (khoảng 2 giờ nếu để 20 giây mỗi đêm), rồi `./demo backup`.
2. Kiểm tra đúng phiên bản: `./demo status` phải cho thấy chạy song song **28 ngày**. Nếu là 14 ngày thì đó là kho của thiết kế cũ, chỉ có Ridge, không khớp với slide.
3. Mở sẵn ba thẻ trình duyệt: trang dự báo, Grafana (**Operations · Prod**, khoảng ngày 01/01–31/12/2019), MLflow Production.
4. Không phụ thuộc vào bản AWS. Dữ liệu của bản đó chạy mỗi tối một đêm và hết vào ngày 26/01/2027, nên sau ngày này sẽ không còn đêm mới để xem.

## Các bước

| Bước | Làm gì | Chỉ vào đâu | Ý cần nói |
|---|---|---|---|
| 1 | Trang dự báo, mở **Xem ngày khác**, gõ 12/10/2019, Enter | Dự kiến **90 túi**, khoảng **72 – 108**, thực tế 108 | Đây là ví dụ ở slide 5: baseline cộng phần chênh |
| 2 | Đổi sang 02/03/2019 | Dòng **"Chưa có số của hôm qua (01/03)"** | Đêm này máy đã dừng và hỏi, có người ghi "chưa biết" thì mới dự báo tiếp |
| 3 | Đổi sang 22/08/2019 | Khoảng 62 – 100, thực tế **106 túi, cao hơn mức đã báo** | Trước đó đã có 6 ngày vượt trong 28 ngày. Hôm nay là ngày thứ 7 nên cảnh báo mở |
| 4 | Grafana, hình **Nights outside the range** | Đường tím chạm vạch 7 từ 22/08 đến 25/08 (và vài lần nữa từ 20/11) | Cùng chuyện đó, nhìn từ phía người giám sát |
| 5 | Grafana, bảng **Decisions** | Dòng ngày **23/08**: cột *why* ghi 7 đêm vượt, cột *quality check* ghi kết quả so bảy mô hình, cột *outcome* ghi "promoted on 2019-09-20" | Một dòng kể đủ: vì sao bắt đầu, so với ai, kết thúc ra sao |
| 6 | MLflow, mô hình đã đăng ký, **phiên bản 4** | Lasso, dữ liệu học, lý do được tạo | Truy được vì sao có phiên bản này |

Nếu thiếu thời gian thì chỉ làm bước 1, 3 và 4.

## Khi có trục trặc

- Trang không mở: ở lại slide 8, hai hình trên slide đủ để kể bước 1 và 4.
- Gõ nhầm ngày: bấm **Mới nhất** rồi chọn lại.
- Được yêu cầu chạy một đêm trực tiếp: nói rõ bản này phát lại dữ liệu năm 2019, và chỉ bảng **Flow runs** trên Grafana, nơi ghi từng lượt chạy thật.
- Được hỏi vì sao bảng **Decisions** ghi "clearly better": đó là khoảng tin cậy của riêng 28 đêm chạy song song đó, chỉ để tham khảo. Quy tắc thay chỉ xét pinball trung bình: lần thay ngày 19/12 vẫn diễn ra dù bảng ghi "not certain". Kết luận của luận văn dựa trên phép so cả thời kỳ ở chương 7, không dựa vào dòng này.
- Được hỏi vì sao cột *dataset* ghi "to 2019-08-22" mà phiên bản 4 chỉ học đến 29/06: cột đó là dữ liệu đã có vào đêm ra quyết định. Lasso được học đến đúng mốc của lần học lại gần nhất, giống bản đang dùng, nên hai bên được so trên những ngày chưa bên nào học.
- Được hỏi về tổng 7 và 30 ngày: có ở bản tại máy, chưa có trên AWS.
