# Hướng dẫn vận hành

Dành cho người trình bày demo và người trực hệ thống. Mọi thao tác dùng một lệnh: `./demo`. Chạy `./demo` không đối số để xem danh sách.

Tài liệu này nói về bản chạy bằng Docker Compose. Bản trên AWS: [infra/ecs](../infra/ecs/README.md).

## Bắt đầu

```bash
./demo up        # tải dữ liệu, build, khởi tạo Dev, khởi động, tự kiểm tra, in địa chỉ
./demo status    # một màn hình: đã tới đêm nào, model nào, có cảnh báo không
```

Ví dụ `./demo status` (giá trị minh họa):

```
Production prod_zenodo_2019.db · chế độ replay
  Đêm gần nhất   2019-08-28 (ghi lúc 2026-12-23 09:12:03 UTC) · sai số ngày gần nhất 3.912
  Model          champion v3 · shadow v4 ngày 5/28
  Cảnh báo mở    không
  Tự động        đang bật (train lại, đổi model)
  Lịch           đang chạy, 20 giây mỗi đêm · đêm tới 2026-12-23 09:12:23 UTC
  Đang chạy      không
  Dịch vụ        9 dịch vụ, tất cả ổn
```

## Bạn thấy gì

- **Production** là năm 2019, chạy từ kho trống. Bootstrap đo mức tham chiếu trên 112 ngày cuối năm 2018, rồi **mỗi đêm là một lượt `nightly` của Prefect**: nạp số thực, kiểm tra dữ liệu, chấm dự báo cũ, cập nhật cảnh báo, làm phần việc với mô hình ở bảng dưới, phát hành dự báo mới. Mặc định 20 giây thực là một đêm (cả năm khoảng 2 giờ nếu chạy kịp lịch). Hết 31/12/2019 thì dừng.
- **Dev** là năm 2018 đã phát lại đến 25/04/2018, để thử mà không đụng Production. Dev vẫn chạy vòng lặp của **thiết kế trước** (chỉ Ridge, vòng kiểm tra rồi chạy thử), vì các nghiên cứu cũ và notebook 06 đến 12 dựa vào nó. Muốn thử đúng cách Production chạy thì dùng [bản diễn tập 2018](#chạy-thử-không-đụng-2019). Điều khiển Dev cần khóa (`./demo key`).
- `./demo` và AWS dùng cùng cấu hình `configs/public/ops_zenodo_prod2019.yaml`: cả bảy loại mô hình học lại từ đầu. Tinh chỉnh LightGBM là chế độ tùy chọn (mục [Bật tinh chỉnh LightGBM](#bật-tinh-chỉnh-lightgbm)). Thời gian ghi của mỗi lượt chạy là giờ thật; chỉ các ngày của 2019 là phát lại từ dữ liệu có sẵn.

### Production làm gì với các mô hình

| Khi nào | Hệ thống làm gì |
|---|---|
| Ngày thiếu số, tổng bằng 0, dưới 1/5 hoặc trên 5 lần mức thường ngày | **Dừng và hỏi người**, chưa đưa ra dự báo. Người trả lời ở [trang nhập số liệu](#nhập-số-liệu-bằng-tay), rồi đêm chạy lại |
| Mỗi 90 ngày, tính từ 01/01 | Cập nhật mô hình đang dùng (và mô hình đang chạy thử, nếu có). Mặc định, cả bảy loại **học lại từ đầu** trên toàn bộ lịch sử. Khi bật `policy.finetune`, LightGBM được **tinh chỉnh**: giữ các cây cũ, thêm 10 cây cho mỗi mức, học từ những ngày sau lần cập nhật trước. Khi đó LightGBM vẫn học lại từ đầu nếu một ngày đã học được sửa số, vì cây cũ không tự quên số sai, hoặc nếu những ngày mới không đủ để thêm hết các cây. Bản mới được dùng ngay, trừ khi dự báo của nó cho 28 ngày gần nhất lệch bản trước trung bình quá 2,6 túi: khi đó giữ bản trước |
| 7 trong 28 đêm gần nhất vượt mức cao đã báo (`upper_misses`) | So cả bảy loại mô hình trên 28 ngày gần nhất. Mô hình tốt nhất, nếu tốt hơn bản đang dùng, bắt đầu chạy thử song song. Lần so sau cách ít nhất 28 ngày |
| Chạy thử đủ 28 đêm | Thay nếu mô hình mới vẫn tốt hơn hẳn; bằng nhau hoặc kém thì giữ bản đang dùng |
| Sai số cao, độ phủ thấp, nhu cầu dưới mức thấp 6 trong 28 đêm, nhu cầu lệch (PSI) | **Chỉ báo người.** Các cảnh báo này tả những tuần vừa qua. Trong nghiên cứu, những ngày sau khi chúng mở không được dự báo tệ hơn rõ ràng, nên chúng không báo trước điều gì và không làm hệ thống đổi gì |

Mô hình khởi đầu là hồi quy phân vị. Căn cứ của từng con số: [so-can-cu.md](so-can-cu.md). Trước ngày 27/12/2026 Production chạy "Adaptive 6" (chỉ Ridge, xét lại khi 6 trong 28 đêm vượt mức cao hoặc mỗi 90 ngày, chạy thử 14 đêm, ứng viên được kém tối đa 5 %); xem nó trong git ở commit `6a2819f` và trong [báo cáo ngày 20/12/2026](meetings/2026-12-20-bao-cao-tien-do.md).

### Các đêm dừng để hỏi khi phát lại

Mức thường ngày là trung bình tối đa 90 ngày trước ngày đang xét, tính khi có ít nhất 28 ngày. Tổng đúng bằng một trong hai giới hạn vẫn qua. Chưa đủ ngày thì chỉ hỏi lại số 0. [Căn cứ và giới hạn của quy tắc](so-can-cu.md).

Khi phát lại từ đầu, tổng thấp của các ngày 15 và 16/02/2018 (diễn tập), 04 và 05/02 cùng 09/03/2019 (Production) làm đêm kế tiếp dừng. Chỉ trong chế độ phát lại, `scripted-operator` xác nhận qua nhật ký nhập rồi chạy lại nếu SHA-256 của tệp Zenodo đã nhận đến hết ngày đó khớp bản công khai (`ZENODO_LOW_DAYS` trong `flows.py`). Đổi một trong hai số, kể cả khi tổng giữ nguyên, cũng cần người kiểm tra. Tháng 12/2019 không có ngày nào như vậy.

Ngày 01/03/2019 thật sự không có trong tệp nguồn, nên đêm chuẩn bị cho ngày 02/03 dừng và hỏi. Khi phát lại một năm đã qua thì không có người trực, nên câu trả lời được viết sẵn trong cấu hình (`simulation.answers`: chưa biết, ghi dưới tên `scripted-operator`). Nó chỉ được dùng **sau** khi đêm đã dừng thật, và đi qua đúng đường mà mọi người nhập đều đi. Hệ thống chạy thật (`OPS_MODE=live`) không đọc mục này.

| Xem ở đâu | Thấy gì |
|---|---|
| Grafana và `/operations`, bảng **Flow runs** | Ngày 2019-03-02 có hai dòng: một dòng `failed · UnknownDays: Chưa có số liệu và chưa ai xác nhận: 2019-03-01...`, xếp ở đầu bảng, và một dòng `ok` |
| Trang dự báo, ngày 02/03 | "Chưa có số của hôm qua (01/03)"; trong **Xem theo tháng**, ngày 01/03 ghi "chưa có" trong 7 ngày đầu, về sau là "không có số" |
| Trang nhập số liệu, và `python -m bloodcast.ops.entry history` | Ngày 01/03/2019, chưa biết, người nhập `scripted-operator` |
| MLflow, thí nghiệm `nightly` | Lượt của đêm 2019-03-02 có `data_problem = yes` |

### Về năm 2019, nói thẳng

Mọi thông số được chọn trên 2017 và 2018. Năm 2019 **không phải tập kiểm tra chưa từng thấy**: ngày 06/12/2026 đã chạy một backtest và một lượt replay 2019 với chính sách cũ hơn (commit `bebdd04`, `bb19072`, `7d37a41`), sau đó còn các lần chạy của hai giao thức. Cách vận hành đang chạy được người làm khóa luận chọn ngày 27/12/2026, **sau** khi đã biết kết quả của nó trên 2019: pinball 4,78, thiết kế trước 5,06, trên cùng 363 ngày. Chưa phân biệt được nó với các cách đơn giản hơn (A, S1, S2, B), và [báo cáo ngày 26/12/2026](meetings/2026-12-26-bao-cao-tien-do.md) khuyên dùng S1. Không chỉnh bất cứ thứ gì theo kết quả 2019. Muốn đổi thông số thì chọn lại trên 2018 và ghi lý do.

## Trang dự báo

Trang dành cho nhân viên bệnh viện, chỉ đọc. Nội dung, câu chữ và quy tắc: [giao thức độ tin cậy](giao-thuc-do-tin-cay.md), phần I. Phần tính nằm trong `src/bloodcast/reliability.py`, phần hiển thị trong `src/bloodcast/dashboard.py`, các con số trong `configs/public/forecast_page.yaml`.

- **Bốn câu nhận xét,** xét theo thứ tự: "Cần kiểm tra thêm" (kể cả khi thiếu số của hôm qua), "Chưa đủ ngày để nhận xét" (hệ thống chưa đủ 28 ngày để xét cảnh báo), "Chưa có kết luận" (thiếu số của hôm qua, hoặc chưa có dự báo cho ngày mai), "Chưa có cảnh báo sai số". Trang không khuyên dùng một con số khác.
- **Ba lý do cảnh báo:** hệ thống đang mở cảnh báo nhu cầu hay vượt mức cao (`upper_misses`); hệ thống đang mở cảnh báo sai số quá cao (`error_too_high`, chỉ báo người); hoặc 365 ngày gần nhất kém hơn trung bình 7 ngày rõ ràng. Hệ thống không có mức `upper_misses` thì trang tự đếm từ 7 trên 28 ngày. Hệ thống không theo dõi sai số thì trang không ghi "Chưa có cảnh báo sai số", mà để trống.
- **Ngày chưa có số** không được chấm và không được điền; trang nêu tên ngày đó. Thiếu quá 7 ngày thì ghi "không có số" thay cho "chưa có".
- **Xem theo tháng** so các tháng với nhau và liệt kê mọi ngày của tháng được chọn, đến hết hôm trước.
- **Hướng dẫn nhanh** chỉ vào từng chỗ trên trang trong bốn bước, mở lại lúc nào cũng được (`src/bloodcast/tour.py`, `tour.js`). **Định nghĩa kỹ thuật** chỉ hiện trong demo (`BLOODCAST_DEMO_OVERLAY=1`).
- Trong demo, **Xem ngày khác** cho chọn hoặc gõ ngày rồi nhấn Enter, và có nút đến ngày có cảnh báo mới hoặc đổi mô hình. Số thực của ngày đó được ghi riêng vì chỉ biết sau khi đã dự báo.

## Ai dùng địa chỉ nào

| Địa chỉ (`./demo open`) | Dùng để | Ai |
|---|---|---|
| Dự báo (web) | dự báo, số thực, bảng theo tháng | mọi người |
| Vận hành (Grafana) | đúng giờ không, thời gian và lỗi từng đêm, sai số, độ phủ, cảnh báo | người giám sát |
| MLflow Production | hồ sơ các lần chạy thật: train, gate, shadow, model registry | người giám sát, kỹ sư |
| MLflow bàn làm việc | thí nghiệm, nghiên cứu, Dev 2018 | kỹ sư ML |
| Prefect | từng lượt chạy đêm và nhật ký | kỹ sư |

**Trang Vận hành** (`http://127.0.0.1:8000/operations`) do API phục vụ và hiện cùng số liệu với dashboard Operations của Grafana (cùng câu
SQL), không cần container, plugin hay mật khẩu riêng. Trang không có đăng nhập, như các đường khác của API: giữ cổng 8000 ở `127.0.0.1` và mở
từ xa qua SSH hoặc SSM tunnel. Trang tự tải lại mỗi phút; chọn ngày ở ô *Day shown*. Cảnh báo dịch vụ và đồ thị tải của API mở ở Prometheus.

Ngoài `./demo`, Grafana là tùy chọn: đặt `GRAFANA_ADMIN_PASSWORD` trong `.env` rồi chạy `docker compose --profile grafana up -d`; volume
`grafana-data` và cấu hình cũ được giữ nguyên. Khi nâng cấp từ bản có Grafana, container cũ vẫn chạy cho tới khi dừng nó:
`docker compose --profile grafana stop grafana`.

Mở Grafana theo địa chỉ do `./demo open` in ra, chọn **Operations · Prod** hoặc **Operations · Dev** và khoảng ngày muốn xem. Hàng **Now** (các ô có `latest` ở tiêu đề) luôn là trạng thái hiện tại, không theo ngày. Tiêu đề như "last 28 nights at each date" nghĩa là mỗi điểm tính trên 28 đêm kết thúc ở ngày đó. Vùng tô là thời gian một cảnh báo mở; chỉ vào mép trên để xem ngày và ngưỡng. Bảng **Decisions** ghi mỗi quyết định một dòng, từ lúc kiểm tra ứng viên đến khi dùng hoặc loại; phần **Shadow model** (gập lại) so ứng viên với bản đang dùng trên cùng những đêm. Dashboard **Service** chỉ có những gì là thời gian thật.

**Trên máy chạy Compose**, các máy chủ này (trừ trang nhập số liệu, mặc định tắt) không có đăng nhập và chỉ nghe trên `127.0.0.1`. Ai mở được Grafana đều truy vấn được toàn bộ kho vận hành (chỉ đọc), và ai tới được cổng API đều đọc được `/export.zip`. Giữ chúng ở `127.0.0.1`, hoặc đặt sau một lớp đăng nhập nếu mở ra ngoài.

### Một địa chỉ chung (tùy chọn)

Lớp phủ `docker-compose.navbar.yml` thêm một dịch vụ `navbar` (nginx) và gộp các giao diện vào một địa chỉ có thanh **Bloodcast | Dự báo | Vận hành | Mô hình**. Không dùng tệp này thì hệ thống chạy như cũ.

Trên [AWS](../infra/ecs/README.md#trang-công-khai), CloudFront cho xem **Dự báo** công khai và yêu cầu đăng nhập để xem **Vận hành** và **Mô hình**. AWS không chạy trang nhập số liệu hay bàn làm việc.

```bash
# trong .env (tên trong MLflow, không phải mã số; để trống thì mở danh sách):
#   BLOODCAST_BAR_MODEL=platelet-demand
#   BLOODCAST_BAR_DECISIONS=decisions
#   BLOODCAST_BAR_URL=https://...        # chỉ khi mở qua tên miền; mặc định http://127.0.0.1:8500
C="docker compose -f docker-compose.yml -f docker-compose.navbar.yml"
$C up -d navbar grafana                  # bật: http://127.0.0.1:8500 (đổi cổng bằng BAR_PORT)
$C rm -sf navbar && docker compose up -d grafana   # tắt và quay lại như trước
```

- **Chỉ đọc.** MLflow không có đăng nhập và nhận lệnh ghi, nên proxy chỉ cho qua các yêu cầu có trong danh sách của `docker/navbar/default.conf.template`; còn lại trả 403. Danh sách này không bảo vệ các cổng riêng 5000, 5001, 3300: vẫn giữ chúng ở `127.0.0.1`.
- **Nâng cấp MLflow hoặc Grafana:** chạy `tests/test_navbar.py`. Nếu một màn hình thiếu dữ liệu, tìm dòng 403 trong `$C logs navbar`, và chỉ thêm yêu cầu đó vào danh sách khi nó không ghi gì.
- **Đổi kho MLflow:** đổi hai tên ở trên rồi chạy lại lệnh bật.
- **Danh sách chọn lần chạy** (góc phải) chỉ hiện khi `BLOODCAST_BAR_RUNS` có từ hai mục, ví dụ `[{"name":"Tiểu cầu","url":"https://a.example"},{"name":"Hồng cầu","url":"https://b.example"}]`. Mỗi lần chạy là một địa chỉ riêng. Lần chạy dùng dữ liệu bệnh viện phải nằm sau lớp đăng nhập, và đặt `BLOODCAST_BAR_CREDIT=none` vì nó không dùng bộ Zenodo.
- **Tab "Thử nghiệm"** (bàn làm việc MLflow) chỉ hiện khi đặt `BLOODCAST_BAR_MLFLOW_DEV=mlflow-dev:5000`. Tab này cũng chỉ đọc.
- Grafana là dịch vụ có sẵn duy nhất bị đổi: khi bật, địa chỉ cũ của nó tự chuyển về địa chỉ chung. Trình duyệt nhớ lần chuyển này (301), nên sau khi tắt, máy đã mở địa chỉ cũ có thể phải xóa bộ nhớ đệm.
- `navbar` nối ba trong bốn mạng Compose (`front`, `prod`, `bench`) vì phải tới được cả Grafana lẫn hai MLflow.
- Một phần bị dừng hoặc chậm chỉ hiện thông báo trong khung của nó; các tab khác vẫn dùng được.

## Muốn làm gì → làm ở đâu

| Muốn làm gì | Làm ở đâu |
|---|---|
| Khởi động, dừng, xóa làm lại | `./demo up`, `./demo down`, `./demo reset` (reset hỏi xác nhận, `--yes` cho script) |
| Biết ngay hệ thống có đúng giờ không: đêm gần nhất, đêm tới, model, shadow, cảnh báo | Grafana (Vận hành), hoặc `./demo status` |
| Xem dự báo ngày mai và số thực | Dự báo (web) |
| Lấy địa chỉ các giao diện | `./demo open` |
| Xem từng lượt chạy, lỗi, nhật ký | Prefect (`./demo open`), hoặc `./demo logs scheduler` |
| Xem lần train, quyết định gate, phiên bản model của Production | MLflow Production (thí nghiệm `training`, Model Registry) |
| Làm việc ML: thí nghiệm, nghiên cứu, Dev 2018 | Grafana → **Workbench** → MLflow bàn làm việc (`export MLFLOW_TRACKING_URI=...`, xem bên dưới) |
| Biết Production đang chạy bản phát hành nào | `./demo status` (dòng "Bản phát hành") |
| Xem sai số, độ phủ, thời gian chạy từng đêm, lỗi theo thời gian | Grafana (Vận hành) |
| Lấy toàn bộ dữ liệu thô của Production | `./demo export` |
| Tính lại độc lập toàn bộ lịch sử từ dữ liệu gốc | Grafana → **Maintenance** → Prefect: `verify` → Quick run; báo cáo ở tab Artifacts của lượt chạy. Hoặc `./demo verify` |
| Chạy lại các nghiên cứu Dev 2018 | `./demo study` |
| Điều khiển Dev khi trình bày | `./demo key`, rồi nhập khóa ở dashboard |
| Sao lưu, khôi phục | `./demo backup`, `./demo restore TỆP` (hỏi xác nhận) |
| Đóng gói một năm đã chạy xong thành bằng chứng | `./demo seal [THƯ MỤC]` ([hướng dẫn](#niêm-phong-một-năm-đã-chạy-xong)) |
| Chạy đúng cặp image đã diễn tập, không build lại | `./demo up --image MÃ --grafana-image MÃ --seconds GIÂY` |
| Đổi tốc độ đêm | `./demo speed GIÂY` (không build lại) |
| Diễn tập năm 2018 mà không đụng Production | `./demo staging up` ([hướng dẫn](#chạy-thử-không-đụng-2019)) |
| Sự cố: tạm dừng, quay về model trước, đề xuất model | Mục Bảo trì trong [docs/van-hanh.md](#bảo-trì-chỉ-kỹ-sư-khi-có-sự-cố) |

## Hai MLflow

| Máy chủ | Dùng để | Ai ghi | Địa chỉ |
|---|---|---|---|
| MLflow (bàn làm việc của kỹ sư ML) | thí nghiệm, nghiên cứu Dev 2018, môi trường Dev | kỹ sư, `./demo study`, Dev | `./demo open` (mặc định cổng 5001) |
| MLflow Production (hồ sơ các lần chạy thật) | mọi lần chạy Production: train, gate, shadow, model registry | chỉ bootstrap và scheduler (qua Prefect) | `./demo open` (mặc định cổng 5000) |

Hai máy chủ có kho và volume riêng, không dùng chung gì. Container Dev và API không thấy được máy chủ Production, scheduler không thấy được bàn làm việc (hai mạng Compose riêng). **Cả hai không có đăng nhập và chỉ nghe trên 127.0.0.1.** Làm việc trên bàn làm việc từ máy này: `export MLFLOW_TRACKING_URI=http://127.0.0.1:5001` (cổng đúng do `./demo open` in ra), rồi chạy notebook hoặc script như thường.

### Từ bàn làm việc đến Production: chuyển mã, không chuyển model

Không có model, run hay mục registry nào được chép từ bàn làm việc sang Production. Thứ duy nhất đi qua là một commit git (mã và cấu hình) được build thành image. Production tự train model từ bản phát hành đó, trên dữ liệu của mình, và gate cùng shadow của chính nó quyết định. Train lại tự động hằng đêm không đổi.

1. Phát triển và thử trên bàn làm việc (Dev, 2018).
2. Commit mã và cấu hình. Mô hình mới chỉ vào Production dưới dạng một mục trong `policy.models` của cấu hình Production, sau khi một nghiên cứu đã chọn biến và thông số cho nó.
3. CI chạy test; diễn tập 2018 trên staging (`./demo staging up`, xem [Chạy thử](#chạy-thử-không-đụng-2019)).
4. Build bản phát hành. Thêm hay bớt một loại mô hình là một **thiết kế khác**: Production cần một lịch sử mới (xem dưới).

`./demo up` từ chối khởi động hoặc tiếp tục Production khi image build từ thay đổi chưa commit, hoặc khi cấu hình hay dữ liệu **quá khứ** khác với lịch sử Production đã có. Ngày mới và ngày đến trễ được nhận bình thường (xem [Dữ liệu lớn dần](#dữ-liệu-lớn-dần-mỗi-đêm)). Một commit mới với cùng cấu hình được ghi lại tự động trong state (`releases`). Đổi cấu hình hoặc dữ liệu có chủ ý: `./demo up --release "lý do"`. Diễn tập từ working tree: `./demo up --dirty` (các lượt chạy ghi cờ dirty).

### Dữ liệu lớn dần mỗi đêm

Với `daily_feed: true` (cấu hình Production và diễn tập 2018), mỗi đêm hệ thống nhận thêm dữ liệu đến hết ngày hôm trước, kiểm tra, lưu tệp thành một phiên bản DVC, dự báo, rồi ghi vào MLflow (thí nghiệm `nightly`): mã DVC, SHA-256 của tệp, ngày dữ liệu cuối và số dòng. Phiên bản nằm trên máy, trong `<kho>-data/` cạnh kho vận hành; không có remote và không tải lên đâu. `./demo backup` chép cả thư mục này.

| Tình huống | Hệ thống làm gì |
|---|---|
| Ngày mới | Nhận |
| Có ngày chưa có số | Dừng và hỏi, cho đến khi có số hoặc có người ghi "chưa biết"; khi đó mới điền tạm và dự báo. Dev (thiết kế trước) điền tạm trong giới hạn `max_missing_days` |
| Tổng mới nhận, đến trễ hoặc sửa lại bằng 0, dưới 1/5 hoặc trên 5 lần mức thường ngày | Dừng và hỏi, cho đến khi số được sửa hoặc được xác nhận là đúng |
| Tệp Zenodo thiếu trọn tuần | Không suy ra được vị trí từ cột thứ. Đối chiếu số dòng từng tháng với sổ có ngày, sửa tệp nguồn rồi chạy lại. Không đánh dấu “chưa biết” cho những ngày đoán ở cuối tệp |
| Ngày đến trễ | Khi đã qua kiểm tra thì nhận, các đêm sau dùng số thực. Dự báo đã phát hành cho ngày đó được chấm và đánh dấu `late` |
| Ngày quá khứ bị sửa hoặc bị xóa | Dừng, cho đến khi có người chấp nhận bằng `./demo up --release "lý do"` |
| Cấu hình bị đổi | Dừng, như trên |
| Kho thuộc một thiết kế khác (khác chính sách, danh sách mô hình hay tên mô hình) | Dừng trước khi ghi gì, **kể cả khi có lý do**. Các trang vẫn hiện lịch sử cũ. Thay bằng lịch sử mới: `./demo backup`, `./demo reset`, `./demo up`; muốn quay lại thì `./demo restore TỆP` cùng bản image cũ |

**Quy tắc cho MAE báo cáo:** so dự báo đã phát hành với giá trị mới nhất nhận được. Ngày đến trễ và ngày được sửa đều được tính và có nhãn (`late`, `corrected`); giá trị đầu tiên vẫn được giữ. Bảng `monitoring` giữ nguyên những gì từng đêm đã thấy, nên cảnh báo và quyết định cũ không đổi. Màn phát lại lịch sử cũng hiện giá trị của đêm đó, nên có thể khác MAE báo cáo ở những ngày này.

**Tên và mô tả của các thí nghiệm** (chỉ dữ liệu công khai có mô tả). Mặc định các thí nghiệm mang tên `training`, `decisions`, `nightly`, `evaluations`, `comparisons`, `inference` và `monitoring`. Muốn tên hay mô tả khác thì thêm vào tệp cấu hình vận hành trước đêm đầu tiên; đổi tên giữa chừng sẽ mở một thí nghiệm mới:

```yaml
mlflow_experiments:
  nights: {name: platelet-demand-nightly}
  training: {description: "Dòng đầu viết chữ thường, không dùng Markdown."}
```

**Khôi phục một đêm** từ mã lượt chạy MLflow, rồi dự báo lại và so với bản đã phát hành:

```bash
python tools/restore_night.py --run-id MÃ_LƯỢT_CHẠY
```

Lượt mới chỉ ghi tên kho. Công cụ tìm bản lưu ở `$BLOODCAST_STORE_DIR/<tên kho>-data` (mặc định trong `data/ops`). Nếu lưu ở nơi khác, thêm `--data-folder THƯ_MỤC` trỏ tới thư mục chứa công thức và bộ nhớ đệm DVC. Lượt cũ vẫn dùng được đường dẫn đã ghi.

Mã thoát: 0 là giống, 1 là khác, 2 là không khôi phục được (có nêu lý do).

**Giới hạn của bộ kiểm tra độc lập:** `tools/verify_production.py` dựng lại tệp của từng đêm từ một tệp nguồn. Lịch sử có ngày đến trễ hoặc bị sửa không dựng lại được theo cách đó, nên bộ kiểm tra báo `FAIL` và nêu đêm đầu tiên, không cho qua.

### Nhập số liệu bằng tay

Dùng khi một ngày chưa có số liệu, hoặc số liệu của một ngày bị sai. Trang này **mặc định tắt**, chạy riêng, phải đăng nhập và chỉ nghe trên `127.0.0.1`. Trang dự báo và Grafana vẫn chỉ đọc.

```bash
./demo entry on TÊN
```

Lệnh hỏi mật khẩu (chỉ lưu mã băm trong `.env.demo`) và in địa chỉ. Mỗi lần bật chỉ có một người dùng. Tắt bằng `./demo entry off` vẫn giữ số liệu đã nhập. Khi bật hoặc tắt, demo cập nhật liên kết trên trang dự báo đang chạy. Địa chỉ mặc định chỉ dùng trên máy đó. Khi cấu hình Compose riêng, đặt `BLOODCAST_ENTRY_URL` theo địa chỉ trang nhập mà trình duyệt truy cập được. Để trống nếu chưa bật. `BLOODCAST_FORECAST_URL` là chiều ngược lại: trang nhập có liên kết về trang dự báo khi biến này có địa chỉ.

| Nhập gì | Hệ thống làm gì |
|---|---|
| Ngày mới hoặc ngày còn thiếu | Lưu, tạo phiên bản DVC, báo có kịp dự báo tiếp theo không |
| "Chưa biết" | Lưu là ngày thiếu, **khác** với số 0; đêm sau không còn hỏi về ngày đó |
| Số khác thường | Hỏi xác nhận với mọi cấu hình và mọi ngày được nhập hay sửa: tổng bằng 0, thấp hơn mức nền chia cho `extreme_value_ratio` hoặc cao hơn mức nền nhân với cùng hệ số. Cấu hình không ghi tỉ lệ này thì lấy số đã chọn trong `reports/thesis_study/basis/verdicts.yaml`. Ở Production, số bất thường chưa xác nhận làm đêm dừng, kể cả số đến trễ hoặc sửa lại; ở Dev thì không |
| Số thấp hơn hoặc cao hơn **mọi** ngày trong 90 ngày trước đó | Hỏi xác nhận ngay lúc nhập, để bắt lỗi gõ nhầm. Đêm chạy chỉ dừng vì số này nếu cũng vi phạm quy tắc ở dòng trên. Trên dữ liệu công khai năm 2017 đến 2019: 10 đến 12 lần hỏi mỗi năm |
| Số đã có làm đêm dừng | Trang hiện số đó với nút **Số này đúng**. Bấm là xong, không phải nhập lại |
| Sửa một ngày đã có | Phải chọn lý do; giá trị cũ được giữ trong nhật ký |
| Ngày mà tệp nguồn chỉ có một trong hai số | Tính là ngày chưa có số liệu. Nhập đủ hai số, không cần lý do; số đã có được ghi trong nhật ký |
| Ngày tương lai, số âm, không phải số nguyên, trùng ngày | Từ chối |
| Nhiều ngày một lần (dán hoặc chọn tệp CSV) | Kiểm tra từng dòng như trên. Có dòng sai thì không lưu dòng nào và nêu số dòng, lý do. Các dòng khác thường được liệt kê rồi xác nhận chung một lần |

Tệp CSV là UTF-8, tối đa 32 KB, ngăn cách bằng dấu phẩy, chấm phẩy hoặc tab. Hai cột cuối có thể bỏ. `chua_biet` ghi `x` khi chưa có số; `ly_do` ghi như trong danh sách trên trang.

```csv
ngay,cap_cuu,thuong,chua_biet,ly_do
10/01/2018,3,64,,
11/01/2018,,,x,
09/01/2018,2,58,,Nhập nhầm số
```

Mỗi lần lưu ghi lại ai, lúc nào, số cũ, số mới, lý do và phiên bản DVC. Nhật ký chỉ thêm, không sửa. Không nhập thông tin người bệnh.

- Với SQLite, nhật ký nằm trong `<kho>-data/entries.db` và có trong `./demo backup`. Dữ liệu bệnh viện chỉ dùng SQLite trên máy tại chỗ.
- Với PostgreSQL, nhật ký nằm trong cùng kho với dự báo. Khi chuyển máy, hệ thống ghép lại số đã nhập với tệp nguồn. Bản sao lưu trên đám mây giữ nhật ký, mã kiểm tra và tệp dữ liệu của các phiên bản mà máy chạy đêm đã tạo.

- **Dự báo đã phát hành không bao giờ đổi.** Nếu lượt chạy đêm đã đọc dữ liệu, số vừa nhập dành cho đêm sau và trang ghi "KHÔNG KỊP".
- **Sửa một ngày mà đêm trước đã dùng** là đổi dữ liệu quá khứ: đêm sau dừng cho đến khi kỹ sư chấp nhận bằng `./demo up --release "lý do"`. Trang chỉ báo nhân viên rằng số đã lưu và đang chờ duyệt. Phiên bản DVC và giờ UTC của mỗi lần nhập không hiện trên trang; xem bằng `python -m bloodcast.ops.entry history --config <cấu hình>`.
- **Một lần xác nhận** chỉ dùng cho đúng người đó và đúng các số đang hiện. Nếu có ai lưu gì khác trước đó, trang hỏi lại, kể cả khi số đó không còn khác thường. Số đã xác nhận trên trang thì đêm không hỏi nữa.
- **Sửa một ngày thành "chưa biết"** thì ngày đó không còn trong sai số và số ngày đã đối chiếu, tính từ đêm sau. Cảnh báo cũ và nhật ký giữ nguyên.
- **Thiếu từ 7 ngày liền:** tệp nguồn không ghi ngày, nên các ngày sau khoảng trống sẽ bị đọc sai ngày. Trang từ chối và nêu khoảng còn thiếu. Nhập ít nhất một ngày ở giữa trước, hoặc nhập cả khoảng trong một bảng.
- **Đêm đã dừng hoặc bị ngắt giữa chừng:** nhập hoặc sửa số rồi chạy lại. Số nhập sau khi đêm đó đọc dữ liệu vẫn được dùng cho lần chạy lại. Nhật ký thêm một dòng về lần khôi phục (bảng `recoveries`), các dòng cũ giữ nguyên.
- **Mỗi lúc chỉ một lượt chạy đêm** cho một kho. SQLite dùng tệp `<kho>-data/night.lock`. PostgreSQL giữ khóa trong phiên kết nối, kể cả khi hai lượt chạy trên hai máy khác nhau. Lượt thứ hai bị từ chối. Dịch vụ khởi động lại, tạm dừng hay quay về trong lúc đó không động đến dữ liệu lượt đang chạy đã đọc.
- **Tải tệp lên** mà tệp trống hoặc bị đứt giữa chừng thì không lưu gì, kể cả bảng đang dán.
- Số nhập tay được ưu tiên hơn tệp nguồn. Nếu tệp nguồn về sau có thêm thông tin cho ngày đó (ví dụ thời tiết), ngày đó được tính là đã đổi.

Dòng lệnh dùng cùng một đoạn mã với trang: `python -m bloodcast.ops.entry add --help`. Với số khác thường, lệnh hiện số đó và một mã; chạy lại với `--confirm MÃ` để lưu. Lệnh `confirm` cho số đã có cũng vậy.

### Chế độ phát triển

`BLOODCAST_DEVELOPMENT_MODE=1` (hoặc `./demo up --development`) tắt kiểm tra bản phát hành, kiểm tra niêm phong và quy tắc giao thức đóng băng. Mọi lượt chạy khi đó mang nhãn `development, not evidence` trong kho và MLflow. Nhãn ở lại với kho kể cả khi tắt chế độ này: kho đó không niêm phong được và không qua được bộ kiểm tra. Muốn có bằng chứng thì bắt đầu kho mới. Mặc định là tắt.

## Vận hành hằng ngày

Người giám sát chỉ quan sát; kỹ sư chỉ can thiệp khi có cảnh báo (xem mục Bảo trì).

| Cảnh báo Prometheus | Ý nghĩa | Việc cần làm |
|---|---|---|
| `ApiDown` | API không trả lời quá 2 phút | `./demo logs api`, rồi khởi động lại dịch vụ |
| `OpsStoreUnreadable` | API không đọc được kho SQLite | Kiểm tra volume và quyền ghi; kiểm tra bootstrap đã chạy (`./demo logs bootstrap`) |
| `NightlyRunMissing` | Chưa ghi nhận đêm mới trong 15 phút (chế độ replay; 26 giờ khi chạy thật) | Mở Prefect, xem lượt `nightly` bị lỗi. Lỗi `UnknownDays` hoặc `UnusualValue` là hệ thống đang chờ người trả lời về số liệu: xem [Nhập số liệu bằng tay](#nhập-số-liệu-bằng-tay). Lượt chạy sau tự bù những ngày còn thiếu. Giữ `./demo speed` dưới 900 giây |
| `ForecastScoreTooHigh` hoặc `ForecastScoreCritical` | Pinball trung bình vượt ngưỡng cảnh báo hoặc nghiêm trọng. Ưu tiên mức nghiêm trọng khi vượt cả hai | Đối chiếu số thực trước. Nếu dữ liệu đúng, xem bảng **Decisions** có vừa thay mô hình không, rồi báo kỹ sư cân nhắc `./demo rollback` |

Prometheus chỉ hiển thị cảnh báo; bản này chưa gửi email hay tin nhắn. Bản trên AWS thì [có gửi email](../infra/ecs/README.md#khi-có-thư-cảnh-báo).

## Bảo trì (chỉ kỹ sư, khi có sự cố)

Production chạy theo lịch mỗi đêm; không có nút chạy tay và người giám sát không cần quyết định gì. Đây là điểm vào duy nhất cho kỹ sư khi có sự cố: mọi thao tác chạy bằng `./demo` ở terminal, không có trên trang web hay Grafana (chỉ quan sát).

| Việc | Lệnh |
|---|---|
| Tạm dừng / bật lại tự động | `./demo pause "lý do" "tên"` · `./demo resume "tên"` |
| Quay về model trước | `./demo rollback "lý do" "tên"` |
| Sao lưu / khôi phục | `./demo backup` · `./demo restore TỆP` |
| Tính lại độc lập toàn bộ lịch sử từ dữ liệu gốc | Grafana → **Maintenance** → Prefect: `verify` → Quick run; báo cáo ở tab Artifacts của lượt chạy. Hoặc `./demo verify` |
| Nhật ký một đêm lỗi | Grafana, bảng **Flow runs** (đêm lỗi xếp đầu), bấm vào trạng thái để mở thẳng lượt Prefect đó; hoặc `./demo open` → Prefect → Runs → lượt `nightly` → tab Logs |
| Nhật ký dòng lệnh của scheduler | `./demo logs scheduler` |

Cột `run` mở lượt MLflow của đêm đó. Ô trạng thái mở nhật ký của đêm khi lượt chạy có địa chỉ nhật ký (qua `BLOODCAST_PREFECT_URL` với Prefect, `BLOODCAST_RUN_LOGS` hoặc `log_url` CloudWatch trên AWS); lượt không có địa chỉ thì chỉ hiện trạng thái. Dashboard Dev không có bảng này vì Dev không chạy theo lịch.

Chi tiết ba lệnh đầu:


```bash
./demo rollback "sai số tăng sau khi thay model" "tên người trực"
./demo pause    "đang kiểm tra dữ liệu nguồn"   "tên người trực"
./demo resume   "tên người trực"
```

Không nhập lý do hoặc tên thì lệnh hỏi. Cả ba đi qua Prefect (các deployment `rollback`, `pause`, `resume`): nếu một đêm đang chạy thì lệnh xếp hàng sau đó, rồi in kết quả. Lý do và người thực hiện được lưu trong nhật ký sự kiện.

- **Quay về** đưa lại bản ngay trước đó (bản trước lần thay mô hình, hoặc trước lần huấn luyện lại gần nhất), dừng lượt chạy thử đang có, tính lại hiệu chỉnh khoảng và **tạm dừng tự động**. Có hiệu lực từ dự báo kế tiếp; dự báo đã phát hành giữ nguyên. Lệnh nêu rõ điều này và hỏi xác nhận (`--yes` để bỏ qua).
- **Tạm dừng** ngừng train lại và thay model. Dự báo và giám sát vẫn chạy mỗi đêm.
- **Bật lại** cho phép tự động hoạt động từ đêm kế tiếp. Nếu cảnh báo vượt mức cao vẫn còn mở và đã đủ 28 ngày kể từ lần so gần nhất, hệ thống so lại các mô hình. Lần huấn luyện lại theo lịch rơi vào lúc tạm dừng thì bị bỏ qua, chờ lịch kế tiếp.

Không sửa alias trực tiếp trên MLflow. SQLite quyết định model đang chạy, alias được đồng bộ lại từ SQLite.

### Đề xuất model mới

Production tự so bảy mô hình của mình khi có cảnh báo và **không nhận ứng viên từ ngoài**: `./demo propose` trên Production báo lỗi rõ ràng và không đổi gì. Muốn thêm một mô hình: chọn biến và thông số cho nó bằng một nghiên cứu, thêm vào `policy.models`, diễn tập 2018, rồi nạp một lịch sử mới. Trên Dev (thiết kế trước), bảng điều khiển của người trình bày vẫn đề xuất được ứng viên trong `configs/public/zenodo_candidates.yaml`.

## Sao lưu và khôi phục

```bash
./demo backup                              # data/backups/bloodcast-NGÀY-GIỜ.tar (+ .sha256)
./demo restore data/backups/bloodcast-....tar
```

`backup` tạm dừng lịch, chờ đêm đang chạy xong, dừng scheduler, API, dashboard, MLflow và Prefect để chép **một thời điểm duy nhất** các kho SQLite (Production, Dev), `mlflow.db` cùng artifact và cơ sở dữ liệu của Prefect, ghi `MANIFEST.json` với SHA-256 từng tệp, rồi **khởi động lại đúng những dịch vụ đang chạy trước đó, kể cả khi lỗi**. Dịch vụ đang dừng thì vẫn dừng, và lệnh không tạo container mới.

`restore` kiểm tra SHA-256 của tệp và của từng phần bên trong **trước khi dừng bất cứ gì**, hỏi xác nhận, rồi thay cả ba phần hoặc không phần nào (nếu lỗi giữa chừng, dữ liệu hiện có được trả lại). Bản sao lưu hỏng thì lệnh dừng và không đổi gì.

**Việc `verify`** chỉ đọc kho vận hành và MLflow Production. Runner riêng kiểm tra bản xuất nhất quán từ cấu hình triển khai trong khi lịch đêm tiếp tục. Xem báo cáo ở tab Artifacts. `Completed`: đủ mọi đêm, mọi mục đạt. `Incomplete`: mọi mục đạt trên phần lịch sử hiện có và kỳ vận hành vẫn đang diễn ra. `Failed`: có mục sai, bị bỏ qua hoặc không chạy được. Ngoài lớp phủ demo, gắn kho Git chứa các commit phát hành vào `/release.git` (chỉ đọc) cho dịch vụ `verifier` và dùng cấu hình Zenodo có vai trò Production.

**Lưu ý truy cập:** `GET /export.zip` của API đọc được bởi bất kỳ ai tới được cổng API (mặc định chỉ `127.0.0.1`); đừng mở cổng này ra ngoài khi dữ liệu không công khai. Liên kết tới Prefect (trên dashboard và trong bảng Flow runs của Grafana) chỉ bật trong demo (`BLOODCAST_PREFECT_URL`), mặc định tắt ở `docker-compose.yml`.

Bản sao lưu chứa dữ liệu công khai Zenodo và kết quả Production; thư mục `data/` do git bỏ qua.

## Niêm phong một năm đã chạy xong

```bash
./demo seal                 # hoặc ./demo staging seal cho bản diễn tập
```

Lệnh làm lần lượt, và dừng ở bước đầu tiên không đạt:

1. Kiểm tra lịch sử đã đủ: mọi đêm, mọi trace, mọi bản ghi MLflow. Thiếu gì thì in ra và dừng, chưa sao lưu gì. Phần thiếu không bổ sung được nữa (ví dụ mất một trace) thì `./demo seal --incomplete` vẫn đóng gói, ghi phần thiếu vào `missing.txt` và ghi rõ gói là KHÔNG ĐỦ BẰNG CHỨNG.
2. Lưu log của các container, rồi sao lưu đúng một lần.
3. Từ bản sao lưu đó: xuất dữ liệu, kiểm chứng độc lập, so sánh với `fixed`, `scheduled`, `ma7`, và khôi phục thử. Bước này chạy trong chính image đã dùng, không có mạng.
4. Ghi SHA-256 của mọi tệp vào `SHA256SUMS`.

Gói có mã nguồn của đúng commit đã chạy (`source.git`), không kèm lịch sử Git. Bản sao lưu gốc nằm ngoài gói vì nó chứa toàn bộ kho; không gửi nó cho người ngoài. Cách dùng gói để chạy lại: [tai-lap.md](tai-lap.md).

## Bật tinh chỉnh LightGBM

Chế độ này cho thấy hệ thống chạy được hai cách cập nhật; chưa có bằng chứng nó chính xác hơn ([kết quả](hoc-lai-va-tinh-chinh.md)). Chọn chế độ khi khởi động lần đầu:

```bash
PROD_CONFIG=configs/public/ops_zenodo_finetune2019.yaml ./demo up
```

Lựa chọn được ghi vào `.env.demo` và giữ nguyên ở các lần chạy sau. Nếu demo đã chạy rồi, `./demo reset` trước (xóa toàn bộ dữ liệu demo, có hỏi xác nhận; muốn giữ thì `./demo backup`).

Hai cách cập nhật không nối tiếp nhau trong một lịch sử. Kho đã có lịch sử theo cách này thì hệ thống từ chối chạy tiếp theo cách kia.

## Chạy thử không đụng 2019

Staging là một bản riêng (project, image, cổng, volume), chạy `configs/public/ops_zenodo_rehearsal2018.yaml`: đúng chính sách của Production, chỉ khác năm và tên. `source_nrows: 1096` nên không thể đọc dữ liệu 2019.

```bash
./demo staging up          # mọi lệnh của ./demo đều dùng được: staging status, staging verify, staging rollback...
./demo staging speed 5     # đi nhanh hơn
./demo staging reset       # xóa bản diễn tập, Production không đổi
```

Chỉ ba cấu hình Production (`ops_zenodo_prod2019.yaml`, `ops_zenodo_finetune2019.yaml`, `ops_zenodo_auto2019.yaml`) có `source_nrows` đủ cho 2019. `tests/test_operations.py` kiểm tra điều này, và `tools/init_demo_env.py` từ chối cấu hình Dev không giới hạn số dòng.

## Dữ liệu nguồn

`./demo up` kiểm tra SHA-256 của tệp zip **và** của tệp CSV giải nén trong mỗi lần chạy. Nếu không tải được, lệnh in đúng các bước làm tay: địa chỉ tải, nơi đặt tệp (`data/external/zenodo_procurement/data+code.zip`) và SHA-256 mong đợi.

## Lưu giữ trace

Lượt train và đánh giá giữ trace lâu dài. Trace dự báo theo khóa `tracing` của cấu hình vận hành:

- **Production và diễn tập 2018:** mỗi dự báo có một trace, giữ mãi (`inference_sample_rate: 1.0`, `retention_days: null`). Cột `forecasts.trace_id` ghi trace của từng dự báo. Sau mỗi đêm hệ thống đọc lại các trace từ MLflow; thiếu trace nào thì log có một dòng cảnh báo, đêm vẫn tính là xong.
- **Dev (không có khóa):** lấy mẫu 5% và xóa sau 30 ngày bởi tác vụ Prefect `trace-retention`, chạy lúc 03:30 mỗi ngày.

Để xóa thủ công trên một máy chủ MLflow, bỏ `--apply` để xem trước (thí nghiệm có nhãn giữ mãi thì không xóa gì):

```bash
.venv/bin/python tools/prune_inference_traces.py \
  --tracking-uri http://127.0.0.1:5000 --experiment TEN_THI_NGHIEM-inference --apply
```

(Địa chỉ MLflow của demo do `./demo open` in ra.)

## Triển khai với nguồn dữ liệu khác

`docker-compose.yml` là toàn bộ sản phẩm, chạy được không cần lớp phủ demo. Luôn đặt tên project tường minh, vì tên mặc định lấy từ thư mục và có thể trùng một bản triển khai khác trên cùng máy:

```bash
cp .env.example .env            # đặt GRAFANA_ADMIN_PASSWORD
docker compose --project-name TEN_RIENG up -d --build
docker compose --project-name TEN_RIENG exec scheduler python -m bloodcast.flows status
```

Đặt `OPS_CONFIG` tới cấu hình nguồn và `OPS_MODE=live` để chạy theo lịch hằng đêm (`--mode` của dòng lệnh mặc định theo `OPS_MODE`). Các cổng chỉ mở trên `127.0.0.1`: dashboard 8501, API 8000, MLflow 5000, Prefect 4200, Grafana 3300, Prometheus 9090; đổi bằng các biến `*_PORT`, các liên kết trên dashboard theo đúng các cổng đó. Prometheus ghim theo digest; Grafana dựng từ `docker/grafana` (image gốc ghim digest, plugin SQLite kiểm tra SHA-256).

Với dữ liệu bệnh viện, dùng `configs/hospital*.yaml` và kho MLflow cục bộ. Code từ chối ghi kết quả ra ngoài `data/private_reports/` và từ chối máy chủ MLflow từ xa.

Chạy cả Dev và vận hành trên một chế phẩm khác, với bảng tổng theo ngày (mẫu: `configs/templates/hospital_daily.example.yaml`):

```bash
.venv/bin/python tools/run_private_dev.py --config configs/hospital_TEN.yaml      # chọn biến, thông số, mô hình khởi đầu và nhịp huấn luyện từ đầu
.venv/bin/python tools/run_private_policy.py --config configs/hospital_TEN.yaml   # vận hành từng đêm; bị dừng thì chạy lại lệnh này để đi tiếp
```

Dev chỉ đọc các ngày trước ngày vận hành đầu tiên và chỉ chạy một lần cho mỗi thư mục kết quả. Ngưỡng cảnh báo, shadow và cổng huấn luyện lại giữ theo nghiên cứu công khai.
