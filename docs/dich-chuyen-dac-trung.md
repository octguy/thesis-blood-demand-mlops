# Khi nào nên thử huấn luyện lại vì đầu vào thay đổi?

**Khuyến nghị giữ lịch hiện tại và chỉ bật theo dõi khi cần điều tra.** Trên dữ liệu tiểu cầu công khai Zenodo, tuần nào cũng có ít nhất một biến vượt ngưỡng dịch chuyển. Trong hai năm phát lại, thêm thử nghiệm vào lịch 90 ngày chỉ tìm được một ứng viên thắng khi chạy song song. Trên 31 ngày có số thật tiếp theo trước lần huấn luyện định kỳ, ứng viên đó lại tăng pinball gốc trung bình 0,054203 mỗi ngày.

## Đọc một đêm cụ thể

Trong nhánh có lịch, tối 28/10/2019, hệ thống chuẩn bị dự báo cho ngày 29/10. So với 02–29/10/2018, các đầu vào đã dùng từ 01 đến 28/10/2019 thay đổi như sau. Bảng trích bốn dòng đầu trong `scheduled_trial["2019-10-29"].check.features`.

| Biến | Trung bình trước → nay | Khoảng cách KS | Độ nhạy dự báo |
|---|---:|---:|---:|
| `level_90` | 68,45 → 77,84 | 1,000 | 9,390 |
| `exog_min_temp` | 19,00 → 21,54 | 0,607 | 0,075 |
| `exog_max_temp` | 26,68 → 30,21 | 0,429 | 0,000 |
| `dev_roll_mean_7` | −1,97 → −0,69 | 0,321 | 1,374 |

- **Phân phối thay đổi bao nhiêu?** Với từng cột mà phiên bản đang dùng thực sự yêu cầu, kể cả mức nền cộng vào dự báo, đo $D=\max_x |F_{cũ}(x)-F_{mới}(x)|$ trên hai mẫu. Xếp giảm dần theo $D$, hòa thì theo tên. `at` là giá trị đạt cực đại đầu tiên, `cdf_gap` là chênh lệch có dấu, cũ trừ mới. Tại mức nền 69,49, toàn bộ mẫu cũ nằm dưới hoặc bằng mốc chính xác, còn mẫu mới nằm trên. Hai cột hằng giống nhau cho 0, hai hằng khác nhau cho 1. Không cần chia thùng như PSI nhu cầu.
- **Dự báo có nhạy không?** Giữ nguyên mô hình và các cột khác, thay một cột bằng giá trị cùng thứ cách 52 tuần. `impact` là trung bình trị tuyệt đối của thay đổi trên các ngày ghép đủ dữ liệu và ba phân vị gốc. Nhiệt độ tối đa đổi nhiều nhưng không làm dự báo đổi trong phép thử này. Các biến có thể tương quan, phép thay riêng có thể tạo tổ hợp hiếm. Không cộng các độ nhạy, không suy ra nguyên nhân hay độ chính xác từ chúng.
- **Dự báo vừa qua có tệ hơn không?** Pinball gốc 28 ngày là 4,499391, vượt 4,351455, tức 110% trung bình 112 ngày khởi động. Chỉ `level_90` vừa đổi nhiều vừa đủ nhạy trong hai lần đo liên tiếp. Bản thân mô hình đã cộng mức nền mới mỗi ngày nên thay đổi này có thể được hấp thụ dù giữ nguyên hệ số.
- **Học lại có ích không?** Bản học đến hết 28/10 thắng trong 28 ngày từ 29/10 đến 25/11 với 4,229335 so với 4,262935. Chỉ sau đó, từ 26/11 đến 26/12, mô phỏng mới cho dùng thử bản thắng. Lợi thế đã đảo chiều như nêu trên. Không dùng 28 ngày chọn bản thắng để tính lợi ích sau quyết định.

## Quy tắc thử và cách xử lý

`src/bloodcast/ops/feature_drift.py` chạy khi ghi hồ sơ đêm trong `ops/daily.py`. Cấu hình có sẵn không bật chức năng này. Chính sách so bảy mô hình vẫn chỉ phản ứng với `upper_misses`. PSI nhu cầu và quy tắc thay phiên bản cũ giữ nguyên. Luồng nghiên cứu có `study_protocol` bỏ qua chức năng này.

1. Cứ bảy ngày kể từ khi có 28 ngày vận hành, đêm dự báo $T$ đọc các cột đã lưu trong `night_details.features` của $T-28$ đến $T-1$. Tham chiếu lùi đúng 364 ngày, dựng từ lịch sử đã nhận đến đêm đó. Thứ trong tuần trùng nhau và mùa gần nhau, ngày lễ di động vẫn có thể lệch. Lịch được biết trước, thời tiết trễ một ngày. Không sử dụng nhãn $T$ hoặc điểm tính lại sau khi sửa số.
2. Đánh dấu `changed` nếu $D\ge 0{,}40$. Cần cùng biến vượt ngưỡng và có độ nhạy ít nhất 0,5 đơn vị ở hai lần đo liên tiếp cho cùng phiên bản. Phải có đủ 28 điểm thật của phiên bản đó, đã học cách đây ít nhất 28 ngày và pinball vượt ngưỡng trên. Các ngưỡng thử này do người thiết kế đặt để lọc tín hiệu yếu, không phải kết quả tối ưu hay kiểm định thống kê. Hai cửa sổ liên tiếp trùng 21 ngày.
3. Nếu thiếu dòng, giá trị hữu hạn, điểm, ngày nguồn liền trước hoặc thời tiết cần dùng thì xem `gaps`, `scored`, `reference_n`, `current_n` và kiểm tra nguồn trước. Số được điền có thể còn trong trung bình trượt dài sau khi cửa sổ quan sát hết thiếu. Dừng mở thử khi đang tạm dừng, có đối thủ khác, chưa hết 28 ngày từ lần mở trước, sắp học theo lịch hoặc hết kỳ trước khi có thể đánh giá và dùng kết quả. `reason` ghi lý do chính.
4. Chỉ chế độ `trial` mới học lại cùng đặc tả trên các nhãn thật trước ngày kích hoạt. Kiểm tra phân vị hợp lệ và cổng khoảng cách nếu có. Trong thử nghiệm công khai, cả hai nhánh dùng mức 2,595800950768448 trên 28 ngày của cấu hình vận hành. Đây chỉ là kiểm tra độ lệch dự báo cũ và mới, không phải bằng chứng bản mới chính xác hơn.
5. Lưu dự báo thử trước khi nhận nhãn. Đêm sau chỉ cộng điểm khi có số thật cho cả hai bản. Thiếu một ngày thì chờ thêm, tối đa 56 ngày. Tiến trình khởi động lại dựng lại bản học từ đúng mốc cũ và kiểm tra dấu vân tay dữ liệu cùng đặc tả. Hủy nếu chúng đổi, phiên bản đang dùng đổi, có đối thủ khác hoặc tạm dừng. Xem `trial.status`, `start`, `trained_through`, `n`, hai tổng điểm và dự báo từng đêm. Nếu có `error`, kiểm tra nhật ký đêm và dữ liệu trước khi tiếp tục, không nối điểm qua đêm lỗi.
6. Đủ 28 cặp, hòa hoặc thua thì `reject`. Nếu pinball thấp hơn thì `review`. Người vận hành kiểm tra ngày thiếu, sai lệch theo mùa, thay đổi quy trình nhập liệu, độ phủ và lợi ích trên một giai đoạn mới trước khi đề nghị đổi chính sách. Bản thử không đăng ký, không đổi bí danh, không ghi đè dự báo. Nếu thiếu bằng chứng thì giữ bản đang dùng.

## Kết quả trên các đêm đã nhận được nhãn

Để mô phỏng một người duyệt chấp nhận mọi bản thắng, nhánh thử cho dùng bản thắng đến lần học theo lịch kế tiếp. Trong ứng dụng, quyết định dừng ở bước đề nghị xem xét. Mỗi năm thiếu nhãn của đêm cuối vì không chạy đêm tiếp theo. Năm 2019 còn thiếu ngày 01/03. Bởi vậy số ngày khác bảng đã khóa.

| Năm | Ngày chấm | Tuần có biến đổi | Thử thêm | Thắng | Pinball sau chỉnh, theo lịch | Nếu thêm thử |
|---|---:|---:|---:|---:|---:|---:|
| [2018](../reports/thesis_study/exploratory/summary-2018.json) | 364 | 49/49 | 4 | 0 | 3,922976 | 3,922976 |
| [2019](../reports/thesis_study/exploratory/summary-2019.json) | 363 | 49/49 | 2 | 1 | 4,767352 | 4,770770 |

## Tái lập độc lập

Chạy từ gốc kho với môi trường Python đã cài các gói của dự án. Dữ liệu [Zenodo 14651033](https://doi.org/10.5281/zenodo.14651033), CC BY 4.0, tổng D1 + D2. Chương trình đối chiếu SHA-256 của CSV gốc, đọc tối đa 1.096 dòng cho 2018, dùng SQLite trong bộ nhớ và chỉ ghi vào thư mục mới. Không mở kho vận hành hoặc thay đổi giao thức đã khóa.

```bash
export PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
CSV='data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv'
OUT=$(mktemp -d)/drift
python tools/run_feature_drift.py "$CSV" --out "$OUT"
python -m pytest -q tests/test_feature_drift.py
```

`summary-2018.json` và `summary-2019.json` chứa điểm, số lần thử, kết quả từng lần và số ngày dùng bản mới. Hai tệp `nights-*.json` lưu bằng chứng theo nhánh và ngày. Ví dụ đọc bằng `jq`:

```bash
jq '.scheduled_trial["2019-10-29"].check' "$OUT/nights-2019.json"
jq '.metrics.scheduled_trial.outcomes' "$OUT/summary-2019.json"
```

## Bật trên kho diễn tập riêng

Dùng bản sao của `configs/public/ops_zenodo_rehearsal2018.yaml`. Chọn kho, tên mô hình và cơ sở dữ liệu MLflow cục bộ riêng, giữ `daily_feed: true`, giữ thời tiết trễ và không dùng biến môi trường trỏ về hệ thống đang chạy. Thêm khóa cấp cao nhất `feature_drift: observe` để chỉ đo và ghi lý do. Chọn `feature_drift: trial` từ đầu một lần diễn tập mới để tự động mở thử khi đủ điều kiện. Bỏ khóa để giữ nguyên hành vi cũ. Chỉ áp dụng với luồng Zenodo công khai có phiên bản dữ liệu hằng đêm. Không sửa tệp cấu hình gốc hoặc ghép vào lịch sử đang dùng.

Ví dụ chạy với tệp thử đã chuẩn bị, từ thư mục gốc có CSV, môi trường DVC và MLflow cục bộ của dự án.

```bash
export BLOODCAST_DIRECT=1
CFG=/tmp/drift-rehearsal.yaml
python -m bloodcast.flows bootstrap --config "$CFG"
python -m bloodcast.flows night --config "$CFG" --mode replay --until 2018-03-20
```

Trong kho SQLite thử, mở bảng `data_versions`. Truy vấn này lấy đầu vào thay đổi mạnh nhất và kết quả chạy song song. Đọc toàn bộ `recipe.feature_drift.check.features` để đối chiếu thứ hạng và độ nhạy. Những đêm không đến lịch đo vẫn có thể có kết quả thử.

```sql
SELECT forecast_date,
       json_extract(recipe, '$.feature_drift.check.features[0].feature') AS top_feature,
       json_extract(recipe, '$.feature_drift.check.reason') AS reason,
       json_extract(recipe, '$.feature_drift.trial.status') AS status,
       json_extract(recipe, '$.feature_drift.trial.n') AS pairs,
       json_extract(recipe, '$.feature_drift.error') AS error
FROM data_versions
WHERE json_extract(recipe, '$.feature_drift') IS NOT NULL
ORDER BY forecast_date DESC;
```
