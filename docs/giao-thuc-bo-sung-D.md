# Giao thức bổ sung D — kiểm thử và vận hành

Khóa trước khi đo, trên mã `f3d6b13`. [T8 và O2](ket-qua-kiem-tra-do-ben.md)
đã cài 24 lỗi chọn tay và đo thời gian lấy lại dự báo, có ghi nhận thiếu tệp
truy vết. Các bảng `t8_faults.csv`, `o2_drills.csv`, `o2_drill2_fixed.csv`
trong `reports/thesis_study/robustness` chưa đo các câu hỏi dưới đây. Xem
thêm các thay đổi về nhận lượt `71fd3ef`, đăng nhập `82cb984`, nhật ký
`e48243e` và sao lưu `0409815`.

Trước hết dùng `run_robustness_study.agreement` trên dự báo cuốn chiếu,
đối chiếu đủ năm cách và hai năm với `daily_scores.csv` theo [cách tái lập](tai-lap.md).
Sai mô hình, ngày, số thật hoặc sai số tuyệt đối dự báo trên 1e-8 thì dừng.
Không chấm 01/03/2019. Chỉ dùng tiểu cầu Zenodo 14651033 và phép thử
mô phỏng ghi rõ bên dưới. Năm 2018 đã dùng để chọn, 2019 đã xem.
Cả bốn phép là kiểm tra xác định hoặc mô tả, không có kiểm định chính,
không lấy mẫu lại ngày hay hiệu chỉnh Holm. Không đổi thiết lập hoặc khuyến nghị.

## G11. Kiểm thử thấy được những thay đổi nào?

- Năm nhóm hàm trong `src/bloodcast` theo thứ tự sau. Chính sách
  `policy.py:replay,wins_shadow`, chỉnh khoảng `ops/calibration.py:conformal_q,serve,update,run`,
  cổng `policy.py:passes_gate` và `ops/policies.py:_blocked,_distance`,
  dữ liệu `validate.py:validate` và `ops/policies.py:unusual,look_at_newest,look_for_gaps`,
  nhận lượt `cloud.py:_claim,_release_claim`.
- Mỗi bản mô phỏng đổi đúng một phép trong cây cú pháp Python.
  Đổi hai chiều `< ↔ <=`, `> ↔ >=`, `== ↔ !=`, `+ ↔ -` (hai toán hạng),
  `and ↔ or` (cả nút), đảo hằng đúng/sai. Lấy cả từng dấu trong so sánh nối tiếp.
  Xếp theo đường dẫn trong gói, dòng, cột nút, tên lớp nút, thứ tự dấu từ 0.
  Dùng một `random.Random(42)` lấy không hoàn lại 4 vị trí mỗi nhóm
  theo thứ tự nhóm trên (ít hơn thì lấy hết), không chọn lại.
- Đối chứng là mọi tệp `tests/test_*.py` của mã gốc, mỗi tệp một tiến trình
  pytest như CI, ghi số bỏ qua, đo dòng và nhánh bằng coverage.py trên cả
  gói và từng mô-đun, chỉ tiến trình pytest. Lỗi nền thì xử lý môi trường
  và chạy lại trước khi tính. Thử trước các tệp đã đi qua dòng bị đổi,
  ngắn trước. Chỉ tính bắt được khi có kiểm thử hỏng mới do thay đổi.
  Muốn gọi là lọt phải chạy hết mọi tệp với cùng điều kiện và số bỏ qua.
  Đọc từng bản lọt, lập ví dụ phân biệt hoặc giải thích vì sao không đổi
  hành vi. Bất định nếu thiếu lượt, lỗi môi trường hay chưa phân loại được.
  Báo số bắt được trên tổng và trên số có đổi hành vi đã xác định.
  Một ví dụ lọt thật là một chỗ thiếu kiểm thử. Không suy rộng ra mọi lỗi.

## G12. Khi có nhiều người đọc, đêm có cho cùng kết quả?

- Bản riêng SQLite, API và trang dự báo Streamlit, trang vận hành HTML,
  cùng mã và lịch sử C đến 30/11/2019 của O2. Thêm kho mô phỏng 3.650
  đêm bằng cách lặp và lùi ngày các dòng dự báo, giám sát và nhật ký đêm,
  giữ nguyên đoạn cuối và trạng thái. Đây chỉ đo độ lớn kho đọc, không
  giả định có mười năm học lại. Không chạy tải trên dịch vụ đang dùng.
- Từng cỡ kho, khởi động nóng từng đường, rồi 1, 5, 10, 25, 50 người
  mô phỏng cùng bắt đầu, mỗi người lần lượt một GET mỗi đường
  `/forecast/` (HTML đầu của Streamlit), `/operations`, `/forecasts/latest`,
  `/snapshot`. Ba lượt mỗi mức, cả khi chỉ đọc và khi chạy đêm
  01/12/2019 qua `bloodcast.flows` trực tiếp từ bản sao cùng đầu vào.
  Đếm riêng yêu cầu chồng thời gian tiến trình đêm, lặp đêm từ đầu nếu cần.
  Đo tới khi nhận đủ thân, trung vị và phân vị 95% nội suy tuyến tính
  trên các lần thành công, số lỗi HTTP, sai nội dung, quá 30 giây,
  đỉnh RSS lấy mẫu của tiến trình dịch vụ và đêm. Không đo vẽ trình duyệt.
- Đối chứng riêng mỗi cỡ chạy đêm không tải. Đạt trong mẫu nếu không lỗi,
  đúng một lần ghi mỗi vai trò dự kiến, trùng mô hình, phân vị gốc và
  phục vụ (1e-8), quyết định và ngày chốt. Khác hoặc lỗi thì báo hỏng.
  Thiếu chồng thời gian thì chưa kết luận. Không đặt ngưỡng độ trễ sau đo.

## G13. Các quyền trên bản cục bộ có đúng mô tả?

Theo [vận hành](van-hanh.md), [kiến trúc](kien-truc.md) và
[kế hoạch MLflow](mlflow-plan.md), lập bảng yêu cầu HTTP bình thường
trên bản riêng. Ba trường hợp là khách không đăng nhập (người xem),
phiên nhập liệu, khóa trình bày. Ai cũng đọc được API cục bộ, kể cả
xuất kho, và năm trang thanh điều hướng. Qua thanh chỉ xem dự báo,
Grafana, MLflow và bàn thử, thử cả yêu cầu ghi đại diện phải bị từ chối.
Chỉ phiên nhập liệu được lấy mẫu, lưu, xác nhận, lưu bảng. Kiểm tra cả
trang đăng nhập, thoát và sức khỏe. Chỉ khóa trình bày được gọi bảy
đường demo khi bật, không đổi Production, khi tắt phải chặn cả khóa.
Thử từng đường GET/POST của hai ứng dụng FastAPI, ghi mã và kiểm tra
nội dung hoặc dấu vết ghi. Tách quyền qua cửa với xử lý nghiệp vụ.
Sai quyền là hỏng, không quan sát được thì để trống kết luận.
Không kiểm tra lớp đăng nhập bên ngoài, không thử địa chỉ công khai.

Đối chiếu [CI](../.github/workflows/docker.yml) bằng Trivy 0.77.0
trên image ứng dụng và Grafana cục bộ, ghi phiên bản cơ sở dữ liệu,
hệ điều hành, gói, mã cảnh báo và bản sửa. HIGH/CRITICAL có bản sửa
hoặc hệ điều hành hết hỗ trợ thì không đạt theo CI. Tách gói có bằng
chứng dùng trên đường chạy khỏi gói chỉ thấy trong danh mục. Không
suy ra khai thác được từ việc có cài hoặc nạp gói. Thiếu máy quét, cơ
sở dữ liệu hoặc căn cứ về đường chạy thì ghi chưa rõ.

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

- G11 dùng bản riêng không dùng lại bytecode, đối chiếu định danh từng
  kiểm thử kể cả bỏ qua. Môi trường thiếu PostgreSQL hoặc Terraform thì
  ghi riêng, không nhận là đã chạy phần đó của CI. Mẫu số thứ hai chỉ
  gồm số bắt được cộng số lọt có phản ví dụ.
- G12 đếm chồng với tiến trình, không suy ra tranh chấp khóa. Mỗi mức,
  cỡ và đường phải có yêu cầu chồng, tối đa ba lần chạy đêm dưới tải
  mỗi cỡ, giữ mọi lượt. Kiểm tra HTML có gốc ứng dụng Streamlit hoặc
  tiêu đề Operations, JSON đúng ngày, phiên bản, các phân vị và với
  snapshot cả số dự báo chính. Khi chồng chấp nhận trạng thái trước
  hoặc sau, kiểm tra riêng sau đêm phải là trạng thái mới.
- G13 bật cả bàn thử, ghi riêng nơi dùng dịch vụ thay thế. Kiểm tra
  yêu cầu hợp lệ làm đối chứng và không ghi khi từ chối. Thiếu thông tin
  hệ điều hành hoặc máy quét không nhận ra vòng đời thì không đạt theo CI.
- G14 kiểm cả kho Dev, MLflow Dev và Prefect trong bốn phần ops, mlflow,
  mlflow-dev, prefect. Với kho đối tượng mô phỏng, kiểm trên hợp các
  phiên bản đã lưu và phiên bản bền ở máy chạy đêm, loại bản sao lưu
  lồng nhau, khóa đêm, tệp tạm DVC và tệp phụ SQLite, nhật ký so riêng.
  Dùng cơ sở dữ liệu, kho đối tượng và thư mục phiên bản mới ở đích,
  đọc trước khi chạy ứng dụng có thể nâng cấp bảng.

## Thay đổi
