# Giao thức bổ sung D — kiểm tra bản sao lưu

Khóa trước khi đo, trên mã `f3d6b13`. [O2](ket-qua-kiem-tra-do-ben.md)
đã đo thời gian lấy lại dự báo, có ghi nhận thiếu tệp
truy vết. Các bảng `o2_drills.csv`, `o2_drill2_fixed.csv`
trong `reports/thesis_study/robustness` chưa đo các câu hỏi dưới đây. Xem
thêm các thay đổi về nhật ký
`e48243e` và sao lưu `0409815`.

Trước hết dùng `run_robustness_study.agreement` trên dự báo cuốn chiếu,
đối chiếu đủ năm cách và hai năm với `daily_scores.csv` theo [cách tái lập](tai-lap.md).
Sai mô hình, ngày, số thật hoặc sai số tuyệt đối dự báo trên 1e-8 thì dừng.
Không chấm 01/03/2019. Chỉ dùng tiểu cầu Zenodo 14651033 và phép thử
mô phỏng ghi rõ bên dưới. Năm 2018 đã dùng để chọn, 2019 đã xem.
Đây là phép đối chiếu nội dung, không có kiểm định chính,
không lấy mẫu lại ngày hay hiệu chỉnh Holm. Không đổi thiết lập hoặc khuyến nghị.

## G14. Khôi phục vào nơi trống có giữ nguyên nội dung?

Thử cả bốn phần của `demo` qua `ops.store.create_backup/restore_backup`
và đường `cloud.save/load` qua PostgreSQL riêng với kho đối tượng mô phỏng
cục bộ, không kết nối đám mây. Dùng lịch sử công khai O2 và thêm nhật ký
nhập mô phỏng không rỗng. Dừng ghi, lập danh mục nguồn độc lập trước
sao lưu và đích trống sau khôi phục. So hai chiều tên bảng, cột, số dòng
và đa tập toàn bộ dòng kể cả trùng, NULL và mã phiên bản, riêng vận hành,
nhập liệu và MLflow. So đường dẫn và SHA-256 mọi tệp thường, kể cả
mô hình, truy vết, DVC và công thức đêm. SQLite so nội dung logic vì
snapshot có thể đổi byte. Tách tệp tạm, phạm vi ngoài bản sao và tệp vốn
thiếu ở nguồn. Kiểm tra liên kết từ hồ sơ đến tệp. Chỉ đạt trong phạm vi
đã có dữ liệu và khớp hết, thiếu hoặc thừa thì báo, phần rỗng hay chưa
xác minh được không được gọi là đầy đủ.

## Chi tiết sau rà soát độc lập trước khóa

- G14 kiểm cả kho Dev, MLflow Dev và Prefect trong bốn phần ops, mlflow,
  mlflow-dev, prefect. Với kho đối tượng mô phỏng, kiểm trên hợp các
  phiên bản đã lưu và phiên bản bền ở máy chạy đêm, loại bản sao lưu
  lồng nhau, khóa đêm, tệp tạm DVC và tệp phụ SQLite, nhật ký so riêng.
  Dùng cơ sở dữ liệu, kho đối tượng và thư mục phiên bản mới ở đích,
  đọc trước khi chạy ứng dụng có thể nâng cấp bảng.

## Thay đổi

- Ngày 28/12/2026, theo yêu cầu của chủ đề tài sau khi khóa
  `a77a709`, chỉ giữ G14, không thay đổi tiêu chí. G11 đã bắt đầu chạy
  đối chứng, G13 đã chạy phần quét thư viện. Chủ đề tài bỏ hai phép
  trước khi dùng kết quả. G12 chưa chạy. Không dùng số của ba phép này.
- Trước khi đo G14, xác định cụ thể mẫu mô phỏng. Bản O2 đến
  30/11/2019 đã có nhật ký báo thiếu ngày 01/03. Trên mỗi bản riêng,
  ghi thêm một điều chỉnh mô phỏng ngày 30/11 qua chức năng nhập.
  Bản demo thêm kho Dev đến 01/01/2018, kho khởi đầu Dev và hồ sơ
  Prefect cục bộ. So các tệp của cả bốn phần demo, kể cả bộ nhớ đệm
  DVC nếu có. Phép so kho đối tượng mô phỏng chỉ tính các phần bền
  đã liệt kê. Không đo sao lưu lúc đang ghi.
