# Tìm gì ở đâu trong MLflow

MLflow ở đây là bàn làm việc của kỹ sư: nơi giữ bằng chứng cho từng lựa chọn của mô hình. Nhân viên bệnh viện không cần mở nó; họ dùng trang dự báo và Grafana.

## Bắt đầu

1. Mở MLflow, bấm **Experiments**, chọn **0. Bắt đầu ở đây**.
2. Nếu thấy màn hình "Send your first trace", bấm **Model training** ở góc trên bên trái. Chỉ cần làm một lần khi mở thẳng cổng của MLflow (xem mục "Mở nhầm trang" bên dưới).
3. Bấm mũi tên ở cuối dòng mô tả. Trang này nói nghiên cứu đã chọn gì, Production đang dùng gì (đọc từ `configs/public/ops_zenodo_prod2019.yaml`), chắc đến đâu, và có đường dẫn đến từng trang bên dưới.

| Muốn biết | Mở |
|---|---|
| Mỗi mô hình dùng biến nào | `predictors` |
| Vì sao bắt đầu bằng mô hình đó | `models` |
| Bao lâu huấn luyện lại một lần | `cadence` |
| Khi nào cảnh báo, khi nào thay mô hình | `thresholds` |
| Căn cứ của các con số còn lại | `basis` |
| Cả hệ thống có hơn không, khi dữ liệu có lỗi thì sao | `6. Chính sách và lỗi 2018` |
| Kết quả thử cuối | `7. Thử cuối 2019` (chỉ có sau khi nhập kết quả 2019) |

Mỗi trang 1 đến 5 mở ở khung nhìn **Câu hỏi và trả lời**: mỗi quyết định còn hiệu lực là một dòng, có câu hỏi và câu trả lời. Bấm vào tên lượt để đọc lý do; các lượt thử của câu hỏi đó nằm ở mục **Child runs**. Các khung nhìn khác ở nút Views góc trên bên phải, hoặc theo đường dẫn "Biểu đồ" trong mô tả:

| Khung nhìn | Trang | Trả lời |
|---|---|---|
| So sánh | 2, 3 | Mô hình hoặc lịch huấn luyện nào sai ít hơn, và hơn bao nhiêu so với mốc so |
| Theo thời gian | 2, 3 | Sai vào lúc nào trong năm. Chỉ có mô hình khởi đầu và mốc so |
| Sai ở đâu | 2 | Sai nhiều ở ngày thường, cuối tuần, ngày lễ, hay khi dự báo cao hoặc thấp |
| Tinh chỉnh … | 2 | Thiết lập nào của mô hình đó cho sai số thấp nhất |
| Mọi lượt thử | 1 đến 5 | Chỉ so các lượt trong cùng một phép thử và cùng một năm |

Mốc so là **trung bình 7 ngày + sai số quá khứ**. Mỗi lượt ở trang 2 và 3 còn có tệp `model_report.png` (sai khi nào, ở đâu, dựa vào biến nào) và `worst_20_days.csv` (20 ngày sai nhiều nhất).

Khi đọc các nhóm ngày:

- Nhóm chỉ dựa trên điều biết trước ngày đó. Không chia theo nhu cầu thật: ở những ngày nhu cầu cao, mô hình nào cũng có vẻ dự báo thấp.
- "Dự báo cao" và "dự báo thấp" là 20% cao nhất và thấp nhất so với dự báo của 90 ngày trước đó, tính theo từng mô hình. Vì vậy số ngày của mỗi mô hình hơi khác nhau. 28 ngày đầu năm không được xếp.
- Năm 2018 chỉ có 17 ngày lễ, quá ít để xếp hạng các mô hình.

Một số lượt thử phục vụ nhiều câu hỏi cùng lúc nên không nằm dưới câu hỏi nào. Thẻ `not_linked` của lượt ghi lý do.

Trang 6 và 7 được nhập từ thư mục kết quả. Giờ của lượt chạy ở đó là giờ nhập. Ngày chạy thật nằm ở thẻ `study_started`.

**Bên trong chính sách C** (trang 6 và 7). Ba lượt có tên bắt đầu bằng "C ·" trả lời ba câu hỏi:

| Lượt | Có gì |
|---|---|
| Lần huấn luyện lại có đáng không? | Bản cũ và bản mới cùng dự báo những ngày sau mỗi lần huấn luyện lại. Hình `retrainings.png` có khoảng tin cậy. Đây là mô tả, không gộp thành một kết luận chung |
| Dữ liệu thay đổi gì? | Mỗi bản dữ liệu mà mô hình đã học, đặt cạnh bản trước |
| Đêm nào có vấn đề? | Chuyện gì xảy ra và hệ thống đưa ra dự báo nào |

Mỗi bản mô hình của C là một lượt "C · bản …", và cũng nằm ở mục Models với tên như `platelet-demand-policy-study-2018`. Phần mô tả có đoạn code để tải mô hình và lệnh dự báo lại. Lệnh đó so với dự báo đã lưu và không huấn luyện. Đây là bản sao để xem và dùng thử. Hệ thống đang chạy dùng cùng cách C nhưng tự huấn luyện mô hình của mình; chúng nằm ở máy chủ MLflow Production, dưới tên `platelet-demand`.

## Kho lưu trữ

33 thí nghiệm của các thiết kế cũ đã được cất, không bị xóa. Trong **0. Bắt đầu ở đây**, mở lượt **2 · Kho lưu trữ**: mỗi thí nghiệm có một dòng giải thích và một đường dẫn. Danh sách Experiments không hiện chúng, chỉ đường dẫn mở được.

Mang một thí nghiệm trở lại (`NHAT_KY` là tệp `.undo.json` được ghi khi sắp xếp):

```bash
.venv/bin/python tools/organize_mlflow.py --tracking-uri URI --undo NHAT_KY --only zenodo-2018-policies           # xem trước
.venv/bin/python tools/organize_mlflow.py --tracking-uri URI --undo NHAT_KY --only zenodo-2018-policies --apply   # làm
```

Nên dùng cách này thay cho lệnh `mlflow experiments restore`: lệnh đó mang về cả những lượt đã bị xóa riêng từ trước.

Một việc cần mang thí nghiệm cũ trở lại trước: `tools/check_demo.py` tìm `zenodo-2018-policies` và `zenodo-2018-selection`. Chạy lại môi trường Dev thì không cần: cấu hình của nó ghi vào `training`, `evaluations` và các thí nghiệm cùng bộ tên.

`Default` cũng được cất. Vì vậy một lệnh ghi vào MLflow mà quên chọn thí nghiệm sẽ báo lỗi, thay vì lặng lẽ ghi vào `Default`. Các mô hình đã đăng ký vẫn tải được bình thường.

## Sắp xếp và hoàn tác

Từ ngày 27/12/2026 các thí nghiệm có tên ngắn (`predictors`, `models`, `cadence`, `thresholds`, `basis`) và thẻ của công cụ bắt đầu bằng `workbench.`. Kho cũ còn tên `thesis-v2-…` vẫn chạy được: các công cụ nghiên cứu dùng tiếp tên cũ và báo rõ, còn `organize_mlflow.py` đổi tên. Các lượt thử đã xong vẫn được nhận ra, vì chúng được tìm theo dữ liệu, mã và thiết lập, không theo tên.

Công cụ chỉ in kế hoạch cho đến khi có `--apply`. Nó chỉ nhận địa chỉ bàn làm việc `http://127.0.0.1:15001`, hoặc `sqlite:///TỆP` khi thử trên một bản sao. Mọi địa chỉ khác đều bị từ chối.

**Trên bàn làm việc, `--apply` chỉ chạy sau lần thử năm 2019** (bản sao `sqlite:///TỆP` thì lúc nào cũng được). Phải có thẻ Git `prod2019-protocol-v2` và thư mục đã đóng dấu của phần so chính sách năm 2019, làm từ đúng commit có thẻ đó. Đưa thư mục này vào bằng `--policy-study`.

Ngay trước khi làm, sao lưu cơ sở dữ liệu:

```bash
sha256sum BAN_SAO.db > BAN_SAO.sha256
.venv/bin/python tools/organize_mlflow.py --tracking-uri http://127.0.0.1:15001 \
  --policy-study CHINH_SACH_2019 --fault-study LOI_2019 --policy-study CHINH_SACH_2018 --fault-study LOI_2018 \
  --apply --backup-record BAN_SAO.sha256
```

- Bản sao phải được làm trong vòng một giờ, là một tệp riêng (không phải liên kết cứng) và giống hệt kho hiện tại. Nếu ai đó ghi thêm vào MLflow sau khi sao lưu thì phải sao lưu lại.
- Một thư mục kết quả chỉ được nhận khi dữ liệu của nó là tệp công khai và chính công cụ đã tạo ra nó làm lại được mọi bảng, giống đến từng byte. Phần lỗi phải đi cùng phần chính sách mà nó dựa vào.
- Chỉ các bảng có tên trong công cụ, `study.yaml` và `seal.json` được đưa vào MLflow.
- Khi thử trên bản sao `sqlite:///TỆP`, thêm `--artifacts THU_MUC`: bản sao thư mục artifact, nơi có tệp của các lượt chạy.

Hoàn tác tất cả: `--undo BAN_SAO.sha256.undo.json --apply`. Nhãn và mô tả cũ được trả lại, thí nghiệm cũ được mang về, còn các trang do công cụ tạo thì được cất đi. Nếu bị ngắt giữa chừng, chạy lại đúng lệnh đó. Nhật ký chỉ dùng được cho kho mà nó được ghi.

Nếu ai đó đã sửa một mô tả, hoặc đã sửa hay thêm lượt chạy vào một trang do công cụ tạo, công cụ báo `CONFLICT` và giữ nguyên chỗ đó. Hai thứ không trả lại được là giờ "Last modified" và giờ xóa mà MLflow tự ghi.

- Khi nhập kết quả chính sách, công cụ tải các bản mô hình của C và kiểm tra rằng chúng cho lại đúng từng dự báo đã lưu. Nếu không, công cụ dừng. Thêm `--without-versions` để nhập phần còn lại mà không có các bản mô hình.
- Hoàn tác xóa mô hình đã đăng ký `platelet-demand-policy-study-…` do công cụ tạo ra, vì MLflow không có kho lưu trữ cho mô hình. Tệp của mô hình vẫn nằm trong các lượt đã cất, nên chạy lại công cụ thì có lại. Nếu có người đã sửa mô tả hoặc thêm alias thì công cụ để nguyên và báo.

**Phần ở lại sau khi hoàn tác.** MLflow không cho xóa số đo và tệp đã ghi vào một lượt chạy. Với mỗi lượt được so ở trang 2 và 3 (50 lượt), những thứ sau ở lại:

- số đo `daily_abs_error`, `mae_28d`, `coverage_28d`; `mae_…`, `coverage_…`, `days_…` của năm nhóm ngày; `below_q10`, `below_q50`, `below_q90`
- tệp `model_report.png`, `worst_20_days.csv`, `learned_by_refit.csv`

Chúng được tính từ `forecasts.csv` và `refits.csv` có sẵn của lượt, không huấn luyện lại. Trước khi ghi, công cụ tính lại MAE và độ phủ từ các tệp đó và dừng nếu khác số đã lưu. Số đo, tham số và tệp cũ không đổi. Lượt nào được đặt tên dễ đọc thì tên cũ nằm ở thẻ `original_name`; hoàn tác trả lại tên cũ.

Tên trang, lời giải thích và danh sách thí nghiệm cũ nằm trong `configs/public/mlflow_pages.yaml`. Thí nghiệm không có trong danh sách thì công cụ chỉ báo, không động vào. Danh sách Experiments xếp theo lần sửa cuối; khi thứ tự 0 đến 7 bị xáo, chạy lại công cụ.

## Thẻ và tên của mọi bản ghi

Mỗi lượt có tham số `day` và số đo `version` để sắp theo ngày hoặc số phiên bản. Phiên bản là bản được đăng ký, hoặc bản đang dùng nếu so sánh nhiều mô hình hay ứng viên không được đăng ký. `fit_as_of` ghi ngày mốc học khi khác ngày đăng ký. Tên lượt gồm ngày, phiên bản và kết quả hoặc lý do. `none` nghĩa là không áp dụng, `not recorded` nghĩa là không lưu.

**Tham số cố định**

| Tên | Nghĩa |
|---|---|
| `day` | Ngày của bản ghi (YYYY-MM-DD): đêm dự báo cho ngày này, hoặc ngày một quyết định hay một thời gian dùng bắt đầu |
| `data_sha256` | SHA-256 đầy đủ của tệp dữ liệu |
| `config_sha256` | SHA-256 đầy đủ của tệp cấu hình |
| `git_dirty` | Mã nguồn có thay đổi chưa commit hay không |
| `git_head` | Commit đầy đủ của mã đã chạy |

**Thẻ của lượt**

| Tên | Nghĩa |
|---|---|
| `run_type` | Loại bản ghi: training, evaluation, monitoring, night, decision, decision step, comparison |
| `series` | Chuỗi số liệu được dự báo |
| `registered_model` | Tên mô hình trong Model Registry |
| `trigger` | Vì sao có bản ghi: initial, schedule, alert, manual |
| `outcome` | Trạng thái hoặc kết quả: in service, on trial, replaced, rejected, passed, failed... |
| `decision_id` | Mã của quyết định; lọc theo mã này thấy trọn câu chuyện của một ứng viên |
| `data_through` | Ngày cuối cùng đã có số liệu vào tối hôm đó |
| `data_id` | Nguồn dữ liệu · 8 ký tự đầu của phiên bản (mã DVC, hoặc SHA-256 của tệp khi không có DVC) |
| `config_id` | Tên tệp cấu hình · 8 ký tự đầu của SHA-256 |
| `release` | Bản phát hành: commit · image |

**Trace dự báo** có thông tin về dữ liệu, cấu hình, mã nguồn và `decision_id`. Ngày ở đầu mã này là ngày mở quyết định. `target_date` là ngày cần dự báo. Với kho ghi từng đêm, `night_run` dẫn tới lượt có tệp `config.yaml`. Mô tả lượt liên kết tới phiên bản và trace. Khoảng hiển thị lấy cận dưới làm tròn lên và cận trên làm tròn xuống. Tệp `forecast.json` giữ nguyên các số gốc.

| Tên | Nghĩa |
|---|---|
| `target_date` | Ngày được dự báo (YYYY-MM-DD) |
| `model_version` | Phiên bản mô hình đã dự báo |
| `role` | champion (đang dùng) hoặc challenger (chạy thử, không được dùng) |
| `flow_run_id` | Mã lượt chạy của đêm đó |
| `night_run` | Mã lượt ở thí nghiệm nightly của đêm đó: ở đó có tệp cấu hình đầy đủ |

**Thời gian dùng.** `nights_served` đếm các đêm đã phát dự báo, `nights_with_real_number` đếm các đêm đã có số thật. `trial_nights_with_real_number` chỉ đếm các đêm chạy thử có điểm của cả hai bản. Thí nghiệm `monitoring` ghi riêng từng đợt dùng liên tục. Biểu đồ Production dùng ngày dự báo làm trục thời gian và hiển thị mọi đợt. Thời điểm mở lượt vẫn là lúc ghi hồ sơ. Điểm kiểm tra nằm ở `evaluations`, còn điểm chạy thử và tệp `shadow_days.csv` của từng quyết định nằm ở `decisions`.

**Mở nhầm trang "Send your first trace".** MLflow 3.18 không xem thẻ `mlflow.experimentKind` khi chọn trang mở đầu mà xem lựa chọn lưu trong trình duyệt (`mlflow.workflowType`), mặc định là GenAI. Thanh điều hướng đã đặt sẵn lựa chọn này. Mở thẳng cổng của MLflow thì bấm **Model training** ở góc trên bên trái một lần, trình duyệt sẽ nhớ.

**Tên cảnh báo** giống nhau ở MLflow, Grafana và trang vận hành. Mã của quy tắc chỉ dùng trong cấu hình.

| Mã | Trong tên, thẻ và bảng | Trong câu |
|---|---|---|
| `upper_misses` | demand often above the range | nhu cầu hay vượt mức cao |
| `lower_misses` | demand often below the range | nhu cầu hay thấp hơn mức thấp |
| `error_too_high` | forecast error too high | sai số dự báo cao bất thường |
| `coverage_too_low` | too few nights inside the range | quá ít ngày nằm trong khoảng dự báo |
| `demand_drift` | demand has shifted | nhu cầu đã khác dữ liệu học |

**Một quyết định là một lượt** trong thí nghiệm `decisions` (hoặc `...-decisions` nếu cấu hình đặt tên thí nghiệm riêng), mở khi bắt đầu kiểm tra ứng viên và cập nhật đến khi ứng viên được dùng hoặc bị loại. Bảng **Decisions** của Grafana dùng đúng các bản ghi này. Lọc `tags.decision_id = '...'` để thấy lượt kiểm tra, huấn luyện và chạy thử của cùng quyết định.

**Đọc một con số.** Lượt kiểm tra, quyết định và điểm từng đêm luôn có thêm điểm của **trung bình 7 ngày** trên đúng những đêm đó: không hơn được mốc này thì con số không chứng minh gì. Mỗi chênh lệch có khoảng tin cậy 95 % (khối 14 đêm liền nhau) và một câu: `clearly better`, `not certain` hoặc `clearly worse`. Dưới 28 đêm thì không tính khoảng và ghi rõ là quá ít đêm. Quy tắc quyết định **không** dùng khoảng này.

**Mô hình đã học gì.** Mỗi phiên bản có `learned.json` và một dòng trong mô tả: alpha, hệ số theo đơn vị của biến, intercept và phân vị sai số cộng thêm, cùng giá trị của phiên bản được đem ra so sánh.

**Cấu hình.** Mỗi lượt có tệp `config.yaml` và phần tóm tắt trong mô tả, kèm những gì khác với cấu hình trước.
