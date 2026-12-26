# Kiểm tra từng ô trên các trang

> **Lưu trữ.** Hồ sơ của các lần chạy cũ, không còn đúng với hệ thống hiện tại và không được cập nhật nữa.

Kiểm tra ngày 23/12/2026, sau khi lần chạy 2019 kết thúc và được niêm phong, trên đúng hệ thống đã chạy năm 2019 (`46280f9`). Không chạy lại đêm nào và không ghi gì vào kho vận hành.
> Từ 27/12/2026 bảng vận hành được dựng lại: tên ô, cột và cách tính vùng tô khác với bảng dưới đây. Tệp này giữ nguyên làm biên bản của lần kiểm tra cũ.


**Cách làm.** Gửi truy vấn của từng ô qua chính Grafana (`/api/ds/query`) với khoảng ngày mặc định của trang, rồi đếm số dòng và số giá trị khác rỗng. Với trang Production, các đường theo ngày được so với tệp `export.zip` trong gói 2019 đã niêm phong. Sau đó mở từng trang bằng trình duyệt và xem ảnh chụp.

**Kết quả.** Có một lỗi, ở bảng Dev, đã sửa (xem mục 2). Sau khi sửa, ô nào cũng có số liệu thật; những đường hoặc cột trống đều có lý do ghi dưới đây.

## 1. Operations · Prod (01/01/2019 đến 31/12/2019)

| Ô | Số liệu nhận được | Ghi chú |
|---|---|---|
| Environment | Prod · 2019-12-31 | |
| Champion | v5 từ 2019-11-08 | Khớp kho phiên bản MLflow |
| Pipeline · latest | finished | |
| Last run · latest | 2026-12-23 09:13:30 | Giờ thật của đêm cuối |
| Challenger · latest | v7 · ngày 11/14 · 4.054 / 3.839 | Năm 2019 kết thúc khi v7 còn chạy song song |
| Next review · latest | shadow | |
| Auto · latest | on | |
| Open alerts | 2 dòng | `demand_drift`, `error_too_high` |
| Pinball loss | 363 ngày | Khớp gói, sai lệch 0. Đường 28 ngày trống 27 ngày đầu vì chưa đủ cửa sổ |
| Coverage | 363 ngày | Khớp gói, sai lệch 0. Trống 27 ngày đầu như trên |
| Miss above / below | 363 ngày | Tính lại từ thực tế và hai cận trong gói, sai lệch 0. Trống 27 ngày đầu như trên |
| PSI demand | 49 lần đo | Đo mỗi tuần một lần |
| Night duration | 365 đêm | Khớp gói, sai lệch 0. Hai đường `failed` và `interrupted` trống vì không có đêm nào lỗi hay gián đoạn |
| Decisions | 12 dòng | 4 lần đưa vào dùng (gồm phiên bản đầu), 6 lần qua cổng, 2 lần loại. Dòng đầu không có điểm vì phiên bản đầu không có đối thủ. Cột `operator` trống vì không ai can thiệp bằng tay |
| Flow runs | 365 dòng | Cột `error` trống vì không có lỗi |

Giám sát chấm 363 ngày trên 365 đêm: ngày 01/03 không có số thực trong nguồn, và sau 31/12 không còn đêm nào để chấm ngày đó. Bảng so sánh chính sách trong khóa luận chấm 364 ngày vì có tính ngày 31/12 (`docs/giao-thuc-2019.md`).

## 2. Operations · Dev (01/01/2018 đến 31/12/2018)

**Lỗi tìm thấy.** Trang này lấy khoảng ngày mặc định của Production (năm 2019), trong khi kho Dev phát lại năm 2018. Mở thẳng trang từ danh sách của Grafana thì bốn biểu đồ đều trống. Liên kết trên trang dự báo không bị ảnh hưởng vì liên kết đó tự mang khoảng ngày.

**Cách sửa.** Trang Dev dùng khoảng ngày của `configs/public/ops_zenodo_dev2018.yaml`, có một kiểm thử so hai nơi. Chỉ tệp bảng Dev thay đổi. Tệp này được gắn vào container lúc chạy, nên hai image, bảng Production, kho vận hành và gói 2019 giữ nguyên. Commit đóng băng `46280f9` vẫn còn lỗi này.

| Ô | Trước khi sửa | Sau khi sửa |
|---|---|---|
| Environment, Champion, Next review, Auto | Có số liệu | Có số liệu (Dev · 2018-04-25, v2) |
| Challenger · latest | — | —, vì Dev không có phiên bản nào đang chạy song song |
| Open alerts | 1 dòng | 1 dòng |
| Pinball loss | Trống | 114 ngày |
| Coverage | Trống | 114 ngày |
| Miss above / below | Trống | 114 ngày. Hai đường giới hạn trống vì cấu hình Dev không đặt quy tắc đếm số lần vượt |
| PSI demand | Trống | 13 lần đo |
| Decisions | 3 dòng | 3 dòng |

Kho Dev dừng ở 25/04/2018 vì Dev được bước bằng tay, không có lịch chạy đêm. Cũng vì vậy trang Dev không có bốn ô về lượt chạy đêm.

## 3. Service (30 phút gần nhất)

| Ô | Số liệu nhận được |
|---|---|
| Next-Day Forecast, Rolling Pinball Loss, Served Coverage, Raw Model Coverage, Active Champion Version | 85.9 · 10.01 · 67.9% · 64.3% · 5; khớp ngày cuối trên trang Production |
| Time Since Last Store Write | Thời gian thật từ đêm cuối |
| Pinball vs Reference, Interval Coverage, Cumulative Model Alerts | Có đủ các đường. Đường nằm ngang vì năm 2019 đã chạy xong |
| API Requests / sec, API p95 Latency | Có số liệu theo lưu lượng thật. Đường dẫn không ai gọi trong 30 phút thì tốc độ bằng 0 và không có độ trễ |

## 4. Các trang khác

| Trang | Đã thấy |
|---|---|
| Trang dự báo (Streamlit) | Dự báo 31/12/2019: 85.9, khoảng 56.9–120.3; biểu đồ, sổ đối chiếu, tải CSV, liên kết Grafana. Đây là trang cũ; trang mới (25/12/2026) xem [hướng dẫn vận hành](../van-hanh.md#trang-dự-báo) |
| MLflow Production | 7 bản ghi huấn luyện, 7 bản ghi đánh giá, 19 bản ghi quyết định và điểm hằng ngày, đều `FINISHED`; phiên bản 1 đến 7, `champion` là v5, `challenger` là v7 |
| MLflow Production, dấu vết | 447 dấu vết dự báo cho 447 dự báo trong gói (365 champion, 82 challenger). Cột Input và Output trống có chủ ý: hệ thống chỉ ghi ngày, vai trò, phiên bản và mã lượt chạy, không ghi dữ liệu đầu vào hay đầu ra (quyết định D16 trong `docs/mlflow-plan.md`) |
| MLflow bàn làm việc 2018 | Các nghiên cứu 2018 đều có bản ghi. Lượt lỗi hoặc bị dừng được giữ lại và ghi đúng trạng thái |
| Prefect | 367 lượt chạy, đều `Completed`: 1 lượt khởi tạo, 365 đêm và 1 lượt sau khi năm đã hết; 7 tác vụ. Năm tác vụ `challenger`, `pause`, `resume`, `rollback`, `verify` chưa có lượt chạy vì năm 2019 không ai can thiệp; `trace-retention` chưa tới giờ chạy |
| API | Mười đường dẫn đọc đều trả số liệu. `/forecasts` cần ngày bắt đầu và ngày kết thúc |

Thí nghiệm `Default` của MLflow không có bản ghi vì MLflow tự tạo ra nó. Các mục có sẵn trong thanh bên của MLflow như Judges, Prompts hay AI Gateway không thuộc hệ thống này.

## 5. Giới hạn

Số lần bấm cho từng việc (Bảng 6.10 trong khóa luận) do trình duyệt tự động đo, không phải do người dùng thật.
