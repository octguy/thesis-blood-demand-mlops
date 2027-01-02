# Bản đồ tài liệu

Muốn chạy thử ngay thì đọc [README](../README.md) ở thư mục gốc. Muốn chạy lại các thí nghiệm thì đọc [experiments/README.md](../experiments/README.md).

## Tra kết quả trong khóa luận

[Bản đầy đủ](../report/bao-cao.pdf) gồm kết quả theo giao thức, các phép kiểm tra độ bền và thử nghiệm thăm dò. [Slide bảo vệ](../report/bao-ve.pdf) ([bản PowerPoint](../report/bao-ve.pptx), ghi chú người nói nằm trong tệp) đi cùng [kịch bản demo](../report/kich-ban-demo.md). Năm câu hỏi của giảng viên: [slide trả lời](../report/nam-cau-hoi.pdf).

Các tệp `slides`, `kich-ban`, `trinh-bay` và `loi-trinh-bay` trong `report/` là bản cũ, viết theo phiên bản khóa luận trước và còn khuyến nghị cách S1. Không dùng để bảo vệ.

| Nội dung | Mục trong khóa luận | Căn cứ |
|---|---|---|
| Nguồn, ngày cắt, chọn biến và thông số | 4.1–5.3 | [Căn cứ](so-can-cu.md), [bảng nghiên cứu](../reports/thesis_study/) |
| ML và MLOps khi đầu vào đúng, sai hoặc đến muộn | 7.3–7.4 | [Nghiên cứu một ngày](giao-thuc-2019-v2.md), [tái lập](tai-lap.md) |
| Tổ hợp, độ nhạy, sức phát hiện, chi phí và khoảng dự báo | 7.5, phụ lục A | [T1–T12](ket-qua-kiem-tra-do-ben.md), [mức nền và phần lệch](khac-biet-giua-hai-chuoi.md) |
| Khởi động vào các tháng khác nhau, mô hình thống kê, học sẵn và học từ đầu | 7.2 | [G5, G6](ket-qua-bo-sung-B.md), [G15](ket-qua-bo-sung-E.md) |
| Chất lượng đầu vào, thông tin tương lai, sao lưu | 6.3, 6.8, phụ lục A | [G8 với bộ đọc hiện hành](../reports/thesis_study/exploratory/ingestion.csv), [G9](../reports/thesis_study/gaps/C/), [G14](ket-qua-bo-sung-D.md) |
| Triển khai, tải, khôi phục và truy vết | 6.2, 6.7–6.8, phụ lục A | [AWS](../infra/ecs/README.md), [đo tải](ha-tang-va-kha-nang-mo-rong.md), [O1–O3](ket-qua-kiem-tra-do-ben.md) |
| Giao diện, cảnh báo và điều phối | 6.4–6.6, 7.7 | [Nhiều kỳ](du-bao-nhieu-ky.md), [phát lại và mô phỏng](demo-su-dung-du-bao.md) |
| Phát hiện biến thay đổi, cập nhật mô hình và ứng dụng ngoài ngành | 7.6, 7.8 | [Dịch chuyển](dich-chuyen-dac-trung.md), [tinh chỉnh](hoc-lai-va-tinh-chinh.md), [hệ thống làm theo cấu hình](thiet-ke-theo-cau-hinh.md), [thuê xe](thu-tren-chuoi-khac.md) |

## Vận hành hệ thống

| Bạn muốn | Đọc |
|---|---|
| Hiểu hệ thống gồm những gì, và những điều không được phá vỡ | [kien-truc.md](kien-truc.md) |
| Chạy demo, trực hệ thống, xử lý cảnh báo, sao lưu | [van-hanh.md](van-hanh.md) |
| Biết CI kiểm tra gì, phát hành image ra sao | [ci-cd.md](ci-cd.md) (tiếng Anh) |
| Vận hành bản trên AWS | [infra/ecs](../infra/ecs/README.md) |
| Tự đưa bản mới lên AWS, quay về bản cũ | [infra/ecs/CD.md](../infra/ecs/CD.md) |

## Nghiên cứu mô hình

| Bạn muốn | Đọc |
|---|---|
| Biết mỗi lựa chọn tốt khi nào, không tốt khi nào | [bang-lua-chon.md](bang-lua-chon.md), [ket-qua-tot-nhat-khi-nao.md](ket-qua-tot-nhat-khi-nao.md) |
| Biết một con số trong cấu hình lấy từ đâu | [so-can-cu.md](so-can-cu.md), [can-cu-tai-lieu.md](can-cu-tai-lieu.md) |
| Tìm một thí nghiệm trong MLflow | [mlflow-huong-dan.md](mlflow-huong-dan.md); các quyết định: [mlflow-plan.md](mlflow-plan.md) |
| Đọc kết quả kiểm tra độ bền, thử lỗi phần mềm, phục hồi và truy vết | [ket-qua-kiem-tra-do-ben.md](ket-qua-kiem-tra-do-ben.md) |
| So các tháng bắt đầu và các mốc dự báo, kể cả Chronos-Bolt | [Kết quả G5 và G6](ket-qua-bo-sung-B.md) |
| Kiểm tra tệp đầu vào và rò rỉ dữ liệu tương lai | [Kiểm tra bộ đọc](tai-lap.md#kiểm-tra-tệp-với-bộ-đọc-đang-vận-hành), [kết quả về dữ liệu tương lai](ket-qua-bo-sung-C.md) |
| Kiểm tra nội dung sau khi khôi phục bản sao | [Kết quả G14](ket-qua-bo-sung-D.md) |
| Chạy lại các nghiên cứu | [nghien-cuu.md](nghien-cuu.md) |
| Tự tính bảng 4a và 4b, dựng năm Production không cần Docker hoặc kiểm tra gói bằng chứng | [tai-lap.md](tai-lap.md) |

## Giao thức

Các giao thức ghi quy tắc và những thay đổi sau khi khóa. Nhóm lập kế hoạch vòng bổ sung sau khi đã biết kết quả các vòng trước. Giữ nguyên tên và vị trí các tệp vì chương trình, cấu hình và báo cáo đều dùng các đường dẫn này.

| Giao thức | Dùng cho |
|---|---|
| [giao-thuc-so-sanh.md](giao-thuc-so-sanh.md) ([bản v1](giao-thuc-so-sanh-v1.md)) | Chọn biến, mô hình và nhịp huấn luyện lại |
| [giao-thuc-can-cu.md](giao-thuc-can-cu.md), [phần bổ sung](giao-thuc-can-cu-bo-sung.md) | Tìm căn cứ cho từng giá trị |
| [giao-thuc-nguong.md](giao-thuc-nguong.md) | Thử các ngưỡng trên năm 2018 |
| [giao-thuc-phuong-phap.md](giao-thuc-phuong-phap.md) | Rà soát phương pháp trước năm 2019 |
| [giao-thuc-2019-v2.md](giao-thuc-2019-v2.md) | So A, B, C và hai bước trung gian S1, S2 trên năm 2019 |
| [giao-thuc-do-tin-cay.md](giao-thuc-do-tin-cay.md) | Trang dự báo, và câu hỏi MLOps có ích gì |
| [giao-thuc-kiem-tra-do-ben.md](giao-thuc-kiem-tra-do-ben.md) | Kiểm tra độ bền: tổ hợp thiết lập, từng phần của C, mô hình để lâu, sức phát hiện khác biệt |
| [Giao thức bổ sung B](giao-thuc-bo-sung-B.md) | G5 và G6, ngày bắt đầu và các mốc dự báo |
| [Giao thức bổ sung C](giao-thuc-bo-sung-C.md) | G8 và G9, tệp đầu vào và dữ liệu tương lai |
| [Giao thức bổ sung D](giao-thuc-bo-sung-D.md) | G14, đối chiếu nguồn và bản khôi phục |
| [giao-thuc-2019.md](giao-thuc-2019.md), [phan-tich-bo-sung-2018.md](phan-tich-bo-sung-2018.md) | Lần chạy 2019 đầu tiên; báo cáo khóa luận còn dẫn tới |

## Viết khóa luận

| Bạn muốn | Đọc |
|---|---|
| Xem kết quả nghiên cứu và vận hành | [Khóa luận](../report/bao-cao.pdf) |
| Xem kết quả từng phần của MLOps | [Báo cáo tiến độ 26/12 – 28/12](meetings/2026-12-28-bao-cao-tien-do.md) |
| Xem tiến độ cuối tháng 12 | [Báo cáo tiến độ 24/12 – 26/12](meetings/2026-12-26-bao-cao-tien-do.md) |
| Xem các báo cáo trước | [07/12 – 23/12](meetings/2026-12-20-bao-cao-tien-do.md), [đề xuất thí nghiệm](meetings/2026-12-23-de-xuat-thi-nghiem.md) |
| Tìm bài báo cho chương cơ sở lý thuyết | [co-so-ly-thuyet.md](co-so-ly-thuyet.md) |
| Học từ các khóa luận trước | [tham-khao-khoa-luan-truoc.md](tham-khao-khoa-luan-truoc.md) |

## Thêm tài liệu mới

- Có tài liệu cùng chủ đề thì sửa tài liệu đó, không tạo thêm tệp.
- Tạo tệp mới thì thêm một dòng vào bảng ở trên.
- Hết đúng thì xóa. Git vẫn giữ bản cũ: `git log --diff-filter=D --name-only -- docs`.
