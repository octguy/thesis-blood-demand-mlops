# Bản đồ tài liệu

Muốn chạy thử ngay thì đọc [README](../README.md) ở thư mục gốc.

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
| Biết một con số trong cấu hình lấy từ đâu | [so-can-cu.md](so-can-cu.md), [can-cu-tai-lieu.md](can-cu-tai-lieu.md) |
| Tìm một thí nghiệm trong MLflow | [mlflow-huong-dan.md](mlflow-huong-dan.md); các quyết định: [mlflow-plan.md](mlflow-plan.md) |
| Chạy lại các nghiên cứu | [nghien-cuu.md](nghien-cuu.md) |
| Dựng lại kết quả năm 2019 từ gói bằng chứng | [tai-lap.md](tai-lap.md) |

## Giao thức

Mỗi giao thức được khóa **trước** khi chạy thí nghiệm, để kết quả không ảnh hưởng tới quy tắc. Đừng đổi tên hay di chuyển: script thí nghiệm, cấu hình và báo cáo dẫn tới đúng đường dẫn này.

| Giao thức | Dùng cho |
|---|---|
| [giao-thuc-so-sanh.md](giao-thuc-so-sanh.md) ([bản v1](giao-thuc-so-sanh-v1.md)) | Chọn biến, mô hình và nhịp huấn luyện lại |
| [giao-thuc-can-cu.md](giao-thuc-can-cu.md), [phần bổ sung](giao-thuc-can-cu-bo-sung.md) | Tìm căn cứ cho từng giá trị |
| [giao-thuc-nguong.md](giao-thuc-nguong.md) | Thử các ngưỡng trên năm 2018 |
| [giao-thuc-phuong-phap.md](giao-thuc-phuong-phap.md) | Rà soát phương pháp trước năm 2019 |
| [giao-thuc-2019-v2.md](giao-thuc-2019-v2.md) | So ba chính sách trên năm 2019 |
| [giao-thuc-do-tin-cay.md](giao-thuc-do-tin-cay.md) | Trang dự báo, và câu hỏi MLOps có ích gì |
| [giao-thuc-2019.md](giao-thuc-2019.md), [phan-tich-bo-sung-2018.md](phan-tich-bo-sung-2018.md) | Lần chạy 2019 đầu tiên; báo cáo khóa luận còn dẫn tới |

## Viết khóa luận

| Bạn muốn | Đọc |
|---|---|
| Xem kết quả mới nhất | [Báo cáo tiến độ 24/12 – 26/12](meetings/2026-12-26-bao-cao-tien-do.md) |
| Xem các báo cáo trước | [07/12 – 23/12](meetings/2026-12-20-bao-cao-tien-do.md), [đề xuất thí nghiệm](meetings/2026-12-23-de-xuat-thi-nghiem.md) |
| Biết phần nào của báo cáo còn dùng số cũ | [bang-chung-can-lam-lai.md](bang-chung-can-lam-lai.md) |
| Tìm bài báo cho chương cơ sở lý thuyết | [co-so-ly-thuyet.md](co-so-ly-thuyet.md) |
| Học từ các khóa luận trước | [tham-khao-khoa-luan-truoc.md](tham-khao-khoa-luan-truoc.md) |

## Lưu trữ

[luu-tru/](luu-tru/) giữ hồ sơ của lần chạy 2019 đầu tiên và các nghiên cứu cũ, để tra nguồn số liệu. Nội dung không còn đúng với hệ thống hiện tại và không được cập nhật nữa.

## Thêm tài liệu mới

- Có tài liệu cùng chủ đề thì sửa tài liệu đó, không tạo thêm tệp.
- Tạo tệp mới thì thêm một dòng vào bảng ở trên.
- Hết đúng thì xóa. Git vẫn giữ bản cũ: `git log --diff-filter=D --name-only -- docs`.
