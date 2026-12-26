# Nhật ký lần chạy 2019

> **Lưu trữ.** Hồ sơ của các lần chạy cũ, không còn đúng với hệ thống hiện tại và không được cập nhật nữa.

Giờ trong tệp này là giờ thật, UTC. Giao thức: `docs/giao-thuc-2019.md`, tag `prod2019-protocol-v1`.

| Giờ | Việc | Đã làm |
|---|---|---|
| 23/12/2026 07:02 | Kiểm tra điều kiện bắt đầu: 17 trên 17 đạt | Không sửa gì |
| 23/12/2026 07:03 | Gọi `./demo up` một lần, với hai image ghi trong tag, nhịp 20 giây | |
| 23/12/2026 07:12 | Lệnh kết thúc bình thường. Đêm đầu tiên (01/01/2019) chạy xong | |
| 23/12/2026 09:13 | Đêm cuối (31/12/2019) chạy xong. 365 trên 365 đêm thành công, không có đêm lỗi, không có lần gián đoạn nào | Không can thiệp gì trong lúc chạy |
| 23/12/2026 09:15 | Gọi `./demo seal`, xong lúc 09:21. `COMPLETE`, đạt 19 trên 19 phép; sao lưu và khôi phục thử thành công | |
| 23/12/2026 | Tái lập chỉ từ gói trên máy chủ (ARM): 19 trên 19, ba tệp so sánh trùng từng byte | |
| 23/12/2026 09:27 | Tái lập chỉ từ gói trên máy x86-64: 19 trên 19, sai lệch lớn nhất 7.11e-14 | Gói và bản sao lưu đã chép sang máy này, khớp mã băm |
| 23/12/2026 | Đặt tag `prod2019-results-v1` ở máy, chưa đẩy lên GitHub | |
| 23/12/2026 10:30 | Sau khi niêm phong: kiểm tra từng ô trên các trang, tìm thấy và sửa khoảng ngày mặc định của bảng Dev | Khởi động lại riêng container Grafana, cùng image. Kho vận hành, gói và tag giữ nguyên. Chi tiết: `docs/luu-tru/kiem-tra-man-hinh.md` |
