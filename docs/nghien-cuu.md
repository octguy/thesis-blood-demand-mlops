# Chạy lại nghiên cứu mô hình

Để tự tính **bảng 4a và 4b** của báo cáo ngày 26/12, làm theo [hướng dẫn tái lập 2018 và 2019](tai-lap.md). Lệnh `tools/run_policy_study.py` so A, S1, S2, B và C. Hướng dẫn cũng đặt tệp Zenodo tại `data/external/All16-19_feature+demand.csv` cho `tools/run_thesis_study.py`.

Các lệnh dưới đây dành cho những nghiên cứu khác và việc kiểm tra lịch sử dự báo. Để xem hệ thống hoạt động, chỉ cần `./demo up` trong [README](../README.md). Chạy mọi lệnh từ thư mục gốc của repo.

Bảng dưới cho biết mỗi lệnh ghi các lần fit và đánh giá vào kho MLflow nào.

| Lệnh | Kho MLflow | Trace |
|---|---|---|
| `./demo up` | MLflow của bản demo | Train, đánh giá và 5% lượt dự báo |
| `bloodcast.pipeline`, `bloodcast.ops.compare` | Theo cấu hình hoặc thư mục kết quả | Khi đặt `BLOODCAST_TRACE_PUBLIC=1` và nguồn công khai |
| `freeze_predictors.py` trên Zenodo | `data/private_reports/.selection_tracking`, hoặc kho truyền qua `--tracking-uri` | Có |
| Hai notebook chọn biến, `motamedi_eda.ipynb` và `freeze_predictors.py --hospital` | `data/private_reports/.selection_tracking` | Không |
| Vận hành với dữ liệu bệnh viện | Kho cục bộ. Code từ chối địa chỉ máy chủ từ xa | Không |

Trong notebook, kết quả lấy từ bộ nhớ đệm không tạo lượt chạy mới. Các lần fit có trong bộ nhớ đệm từ trước 22/12/2026 không nằm trong thí nghiệm `notebook-predictor-fits`.

## Chạy nhóm nghiên cứu 2018 của thiết kế cũ bằng một lệnh

Đích là `mlflow-dev`. Lệnh từ chối nếu kho đích đã chứa thí nghiệm hoặc model Production (tên trong `configs/public/ops_zenodo_prod2019.yaml`), nếu mã nguồn đang `dirty` hoặc không rõ, và chặn mọi lần đọc tệp Zenodo không giới hạn ở 1096 dòng (đến hết 2018).

```bash
# trong image (tệp dữ liệu gắn vào ở chế độ chỉ đọc; image không chứa dữ liệu)
docker run --rm -v "$PWD/data/external:/app/data/external:ro" --network host --entrypoint python \
  bloodcast:demo tools/run_development_studies.py --tracking-uri http://127.0.0.1:5001
# hoặc từ checkout sạch
.venv/bin/python tools/run_development_studies.py --tracking-uri http://127.0.0.1:5001 [--only backtest,selection,policies,views] [--dry-run]
```

Lệnh chạy lần lượt `backtest`, `selection`, `policies`, `recovered`, `views`, in thời gian dự kiến và thực tế, và ghi mỗi nghiên cứu xong vào thí nghiệm `development-studies-ledger` kèm khóa SHA-256 của code, cấu hình và dữ liệu. Chạy lại với cùng khóa thì bỏ qua; `--force` bỏ qua sổ này. Nó so băm `reports/` và `configs/` trước và sau mỗi nghiên cứu và dừng nếu có thay đổi. Mỗi lần chạy gắn HEAD đầy đủ, cờ dirty, băm code, cấu hình và dữ liệu.

Thời gian đo ngày 22/12/2026 trên máy ARM 4 nhân dùng chung, khi máy còn chạy việc khác: `backtest` 6,3 phút, `policies` 15,2 phút, `recovered` 14,0 phút. `selection` 39,0 phút (418 lần fit).

## Lệnh của từng nghiên cứu 2018 trong thiết kế cũ

| Kết quả | Lệnh (từ thư mục gốc, `TRACKING` là `mlflow-dev`) |
|---|---|
| Backtest 2018, ba chuỗi, chín mô hình (`zenodo-2018-backtest`) | `.venv/bin/python tools/track_zenodo.py --tracking-uri "$TRACKING" --backtest` |
| Sàng lọc biến, chọn mô hình, bổ sung biến (418 lần fit) | `.venv/bin/python notebooks/freeze_predictors.py --tracking-uri "$TRACKING"` |
| Bảng `reports/zenodo_*.csv` và `configs/public/zenodo_candidates.yaml` | `.venv/bin/python notebooks/freeze_predictors.py` (KHÔNG có `--tracking-uri`: ghi đè các tệp đã theo dõi, chỉ chạy khi muốn tạo lại chúng) |
| So sánh chính sách (`reports/zenodo_policy_comparison.csv`) | `env -u MLFLOW_TRACKING_URI -u BLOODCAST_STORE_DIR .venv/bin/python -m bloodcast.ops.compare --output "$RUN_DIR"` rồi `tools/track_zenodo.py --tracking-uri "$TRACKING" --policies "$RUN_DIR"` |
| Views và danh mục thí nghiệm | `tools/track_zenodo.py --tracking-uri "$TRACKING" --views --apply-views` |
| Năm nghiên cứu khôi phục (lịch train lại, hiệu chỉnh, ngưỡng, biến thể ngưỡng, nhìn lại quyết định) | `tools/run_development_studies.py --only recovered`, hoặc từng script `notebooks/06_…` đến `10_…` (xem mục dưới) |
| Ảnh hưởng của cách điền ngày thiếu (`reports/zenodo_imputation_sensitivity.csv`) | `.venv/bin/python tools/imputation_sensitivity.py` |
| Điểm đổi mức (`reports/zenodo_change_points/`) | `.venv/bin/python notebooks/11_change_points.py --tracking-uri "$TRACKING" --out reports/zenodo_change_points` |
| Nhịp huấn luyện lại 1/7/90 ngày, chỉnh trung vị, cảnh báo theo độ lớn (`reports/zenodo_extra_2018/`) | `.venv/bin/python notebooks/12_extra_2018.py --tracking-uri "$TRACKING" --out reports/zenodo_extra_2018` |
| Mô hình thí điểm chín ứng viên | `notebooks/track_model_pilot.py --wheelhouse ... --workspace ...` |

Mỗi lần chạy ở `mlflow-dev` ghi tham số `candidate_spec`: JSON đầy đủ của ứng viên (loại model, tham số, cột đầu vào, các phân vị). Kỹ sư chép nó vào cấu hình Dev rồi commit. Production không đọc `mlflow-dev` và không nhận model hay run từ đó (D20 trong [mlflow-plan.md](mlflow-plan.md)).

## Năm nghiên cứu khôi phục từ lịch sử git

Cập nhật 22/12/2026: năm script `notebooks/06_retrain_schedule.py`, `07_calibration.py`, `08_alert_thresholds.py`, `09_threshold_variants.py`, `10_decision_hindsight.py` được khôi phục từ commit `8f983a4`, giữ nguyên quy trình, lưới tham số và tiêu chí. Mỗi script có phần đầu ghi rõ chỗ đã sửa (nhận cấu hình dẫn xuất, ghi từng thử nghiệm lên `mlflow-dev`, `09` dùng một tiến trình thay vì ba). Các run mang tag `protocol_status=recovered_from_8f983a4`. Đầu vào của `07`, `08`, `10` là kết quả một replay 2018 do code HIỆN TẠI chạy (bản replay gốc không còn), nên đây là tái lập bằng code hiện tại, không phải bản gốc. Kết quả được so với số trong `configs/public/ops_zenodo_dev2018.yaml` ở báo cáo của lần chạy; không cài đặt đóng băng nào được đổi.

Hai lần chạy lại ngày 22/12/2026, chỉ dùng dữ liệu đến 31/12/2018. Cột giữa dùng gradient boosting, là model khởi đầu cũ, và khớp với các số trong cấu hình lúc đó. Cột phải dùng Ridge, là model khởi đầu ở commit `db74250`.

| Nghiên cứu | Gradient boosting | Ridge |
|---|---|---|
| Lịch train lại: không bao giờ / 180 / 90 / 30 ngày (pinball) | 4,412 / 4,369 / 4,366 / 4,351 | 4,004 / 3,985 / 3,978 / 3,979 |
| Hiệu chỉnh khoảng, cửa sổ 56, γ 0 (pinball, độ phủ) | 4,110, 79,7%: thấp nhất trong 25 cách | 3,990, 79,7%; để nguyên 3,984, 76,4%; thấp nhất là cửa sổ 182: 3,979, 77,2% |
| Ngưỡng 1,5 và 0,15: số ngày vượt trong năm validation | 31 và 46 | 47 và 33 |
| Bốn cách đặt ngưỡng kích hoạt (pinball) | 4,212 / 4,266 / 4,382 / 4,382 | 3,984 / 3,983 / 3,988 / 3,988 |
| Nhìn lại quyết định promote / reject | 4/5 đúng, một quyết định chỉ có 52 ngày để so | 1/4 đúng trên đủ 90 ngày; quyết định thứ năm (01/12) chỉ có 31 ngày và sai |

Với Ridge, huấn luyện lại và hiệu chỉnh khoảng đổi kết quả ít hơn nhiều so với gradient boosting. Hiệu chỉnh không còn giảm pinball; nó chỉ đưa độ phủ từ 76% lên gần 80%. Ở dòng cuối, chênh lệch giữa hai bản trong 90 ngày sau mỗi quyết định rất nhỏ (tối đa 0,02 đơn vị), nên đúng hay sai gần như ngẫu nhiên. Không thông số nào đạt mức đặt trước để đổi (`docs/giao-thuc-2019.md`).

Bản gốc của nghiên cứu cuối so quyết định 10/11/2018 trên 90 ngày, tức là đã đọc dữ liệu tháng 1 và 2 năm 2019. Bản hiện tại chỉ chấm ngày có số thực trong 2018 và ghi `full_window = False` cho quyết định đó.

### Giới hạn thiết kế đã đo (2018, thực)

- Thử lại khi cảnh báo còn mở (`adaptive_6_retry`) chưa bao giờ kích hoạt năm 2018: cả năm giống hệt `adaptive_6` (5 gate, `retry=false`, điểm phục vụ giống từng ngày). Với Ridge, `upper_misses` mở từ 28/01 đến 01/02, ngày 04/04, từ 10/04 đến 17/04 và từ 17/12 đến 31/12. Lần nào cũng có ứng viên đang chạy shadow, hoặc chưa đủ 14 ngày kể từ lần xét trước; lần thử lại sớm nhất là 01/01/2019. Kết quả giống nhau KHÔNG phải bằng chứng retry tốt hay xấu.
- Cửa sổ gate (đo với gradient boosting): ở 7 gate có dữ liệu của `adaptive_4` và 5 gate của `adaptive_6_retry`, cửa sổ luôn 28 ngày; chỉ gate đầu tiên (bootstrap) có 7 ngày dự báo trùng champion. Thử cơ chế retry trên 2018 với ngưỡng hạ xuống 2 lần vượt (chỉ để buộc quy tắc chạy, không phải nghiên cứu): retry kích hoạt 13 lần, đúng khoảng cách 14 ngày và không lần nào chen vào shadow; bộ kiểm tra độc lập dựng lại lịch sử này không lỗi. Cửa sổ gate là 28 ngày ở 12 lần và 15 ngày ở 1 lần (ngay sau khi champion vừa đổi). Khi cửa sổ ngắn, gate sàng lọc yếu và quyết định nằm ở 14 ngày shadow.

## Điều không chạy lại được từ code hiện tại

Hồ sơ các lần chạy cũ (trong lịch sử git) ghi rằng các nghiên cứu lịch train lại, hiệu chỉnh khoảng và ngưỡng cảnh báo đã được tái lập. Trước 22/12/2026 các script của chúng chỉ nằm trong lịch sử git (`8f983a4`, bị xóa ở `d329509`). Nay chúng đã được khôi phục và chạy lại được (mục trên); chỉ bản replay gốc làm đầu vào là không còn, nên đầu vào được tạo lại bằng code hiện tại. Cũng không chạy lại được mà không thay code: phân tích EDA trong notebook `.ipynb`.

## Năm 2019 không phải tập giữ lại chưa từng xem

Ngày 06/12/2026 đã chạy một backtest 2019 và một replay 2019 với chính sách cũ hơn (các commit `bebdd04`, `bb19072`, `7d37a41`). Vì vậy 2019 không còn là tập giữ lại chưa từng xem: quy trình được đóng băng sau khi đã có kết quả trên 2019 của phiên bản cũ. Tài liệu này không trích kết quả 2019 nào. Những gì 2019 còn chứng minh được là vận hành đúng quy trình đã công bố từ trước, đêm này sang đêm khác, với thời điểm chạy thật.

## Phân tích và tái lập: cái gì, ở đâu, lệnh nào

| Cần làm | Ở đâu | Lệnh |
|---|---|---|
| Xem câu hỏi của từng nghiên cứu, so ứng viên (pinball, MAE, độ phủ, độ rộng) | `mlflow-dev` trên trình duyệt: Experiments, View đã lưu | mở MLflow, thí nghiệm `zenodo-2018-*` |
| Tái lập một model đã đăng ký hoặc một lần đánh giá/gate (Dev hoặc Production) | một trong hai MLflow, chỉ đọc | `python tools/reproduce_run.py --tracking-uri URI --model TÊN --version N` hoặc `--run-id ID` |
| Đặt Dev 2018 cạnh Production 2019 trong một bảng | cả hai MLflow, chỉ đọc | `python tools/compare_servers.py --dev-uri URI --prod-uri URI --out thư_mục` |
| Kiểm tra toàn bộ lịch sử Production | export + MLflow Production | `python tools/verify_production.py ... --refit` (mục dưới) |
| Chạy lại nghiên cứu 2018 | `mlflow-dev` | `python tools/run_development_studies.py --tracking-uri URI` |

`reproduce_run.py` không import `bloodcast`; train lại từ `training.csv` (hoặc `inputs.csv` và ranh giới các fold) cùng tham số `hp_*`, so với model đã ghi ở 1e-8 và tính lại các số đo từ `predictions.csv`. Kết luận `REPRODUCED` cần cả dự báo lẫn số đo khớp. Kiểu cột lấy từ chữ ký model vì CSV làm mất kiểu. Nó không ghi gì lên máy chủ. `compare_servers.py` ghi rõ trong đầu ra: Dev 2018 và Production 2019 khác năm nên chênh lệch giữa hai bên KHÔNG phải so sánh model. Tái lập chính xác đã được kiểm tra trên đúng loại máy này (aarch64) với phiên bản gói đã khóa (cả trong `.venv` lẫn trong image); CPU khác có thể lệch ở các chữ số cuối.

Mỗi dòng dữ liệu công khai được ghi vào run bằng dataset input gốc của MLflow (tên, digest, nguồn, ngữ cảnh) để giao diện lọc theo dữ liệu; run dữ liệu bệnh viện không có mục này.

## Kiểm tra một lịch sử Production

`tools/verify_production.py` là bộ kiểm tra độc lập: chỉ dùng thư viện chuẩn, numpy, pandas, yaml, và cho `--refit` thêm scikit-learn, LightGBM, XGBoost; không import `bloodcast`. Nó viết lại từng quy tắc từ định nghĩa, nên lỗi thiết kế của hệ thống hiện ra thành chênh lệch thay vì bị lặp lại.

```bash
.venv/bin/python tools/verify_production.py --export export.zip \
  --source data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv \
  --config configs/public/ops_zenodo_prod2019.yaml --mlflow-uri http://127.0.0.1:5000 --refit
```

`export.zip` lấy từ API của Production. `--mlflow-uri` là MLflow Production (không bao giờ là `mlflow-dev`). `./demo verify` chạy đúng lệnh này với đủ tham số. Dòng cuối là kết luận: `COMPLETE` (mã thoát 0) chỉ khi mọi kiểm tra đều chạy, đều đúng và lịch sử đủ số đêm đã định; `FAILED` (1) khi có kiểm tra sai; `INCOMPLETE` (3) khi có kiểm tra bị bỏ qua hoặc lịch sử dừng trước ngày cuối kỳ. Các kiểm tra: băm tệp trong manifest; số thực tế bằng tệp gốc; mỗi ngày đúng một dự báo champion, không thiếu, không trùng; điểm pinball, sai số, độ phủ và giá trị trượt tính lại; khoảng phục vụ tính lại chỉ từ điểm quá khứ; cảnh báo và lịch sử sự cố tính lại, không thiếu, không thừa (kể cả `upper_misses` và `lower_misses`); khoảng cách và lịch train lại, cơ chế thử lại khi cảnh báo còn mở, cửa sổ gate; kết luận gate theo ngưỡng; quyết định shadow, promote, reject; can thiệp thủ công (rollback, pause, resume, đề xuất); trạng thái cuối; mỗi lần train, gate và quyết định trong lịch sử có đúng run MLflow của nó (theo ngày, phiên bản, kết quả và điểm), run không khớp sự kiện nào thì không tính là bằng chứng; commit của các run có thật trong git, sạch, là bản phát hành kho đã ghi, và chứa đúng các tệp cấu hình đang dùng; thiếu băm cấu hình hoặc dữ liệu là lỗi. `--refit` train lại từng model từ dữ liệu thô đến mốc cắt của nó và so dự báo ở 1e-8; việc này cũng chứng minh không rò rỉ dữ liệu tương lai. Nếu mã đang checkout khác mã của bản phát hành đã tạo lịch sử, báo cáo nói rõ thay vì kết luận model sai.

Với cách vận hành bảy mô hình, cùng các mục đó nghĩa là: mỗi lần so mô hình có đúng lúc không, đúng 28 ngày không và kết luận có theo đúng điểm không; mỗi lần chạy thử đủ 28 đêm và thay hay giữ đúng theo điểm; mỗi lần huấn luyện lại rơi đúng lịch 90 ngày và được dùng hay bị giữ lại đúng theo khoảng cách với bản trước. `--refit` huấn luyện lại cả bảy loại mô hình, nên cũng tính lại điểm của từng mô hình trong mỗi lần so.

So lịch sử của đường chạy hằng đêm với nghiên cứu đã xong, từng ngày một (dự báo, khoảng, phiên bản, cảnh báo, mọi quyết định và con số của nó):

```bash
.venv/bin/python tools/compare_with_study.py --store prod_zenodo_2019.db --study THƯ_MỤC_NGHIÊN_CỨU_2019
```

Điều bộ kiểm tra không chứng minh được: giờ phát hành trong kho là giờ của lần phát lại, nên nó cho thấy thứ tự các đêm chứ không cho thấy dự báo có từ trước ngày thật; cách dựng ngày từ tệp Zenodo (cột thứ lệch một ngày) dùng cùng suy luận với hệ thống và chỉ được đối chiếu với cột tháng và năm.

## Chọn biến ngoại tuyến trước khi đăng ký mô hình

[Notebook sàng lọc](../notebooks/predictor_screening.ipynb) thử từng biến và tổ hợp. [Notebook lựa chọn](../notebooks/predictor_selection.ipynb) loại ngược, kiểm tra đóng góp có điều kiện và so sánh với các mốc đơn giản. Chạy từ thư mục gốc để lấy cùng bằng chứng mà không cần mở notebook. Hai lệnh đầu tạo đề xuất, hai lệnh sau kiểm tra hợp đồng trên dữ liệu giả lập.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
.venv/bin/python notebooks/freeze_predictors.py
.venv/bin/python notebooks/freeze_predictors.py --hospital
.venv/bin/python notebooks/freeze_predictors.py --validate
.venv/bin/python notebooks/freeze_predictors.py --hospital --validate
```

- Zenodo chỉ chấm các ngày năm 2018. Đọc [điểm phát triển](../reports/zenodo_selection.csv), [danh sách đề xuất](../reports/zenodo_shortlists.csv), [sổ kiểm tra từng biến](../reports/zenodo_conditional.csv) và [kết quả thêm nhóm biến](../reports/zenodo_enrichment.csv). Cột `Feature` là tên dùng trong YAML.
- Bệnh viện chỉ chấm tháng 1–8/2026. Giữ `configs/hospital_candidates.yaml`, các báo cáo `data/private_reports/hospital_*.csv`, cache và kết quả chạy notebook ở kho riêng cục bộ. Không đưa chúng vào Git công khai.

### Từ đề xuất đến vận hành

1. Xem [YAML đề xuất](../configs/public/zenodo_candidates.yaml) và bằng chứng giai đoạn 3. Nhãn `Challenger` trong bảng chỉ đánh dấu biến vượt kiểm tra có điều kiện. `Watchlist` là giả thuyết còn bất định. Ví dụ, thêm `yesterday_Usage` (`lag_1`) vào Ridge giảm pinball 2,89% nhưng khoảng tin cậy 95% từ −0,34% đến +6,32% vẫn chứa 0. Với LightGBM và XGBoost, cân nhắc `holiday_x_weekday`.
2. Giữ phương án tối giản hoặc sao chép trọn mục dưới tên mới như `ridge_lag1`. Khai báo `kind`, `params`, danh sách `columns` có thứ tự và lý do trong `notes`. Đồng bộ khối `features` của pipeline với các biến cần dùng, kể cả cửa sổ trượt, lịch lễ và độ trễ thời tiết. Giữ các biến champion vẫn cần. Chạy `--validate --candidate-name ridge_lag1` để thử fit và dự báo qua `FeatureModel` mà không ghi vào registry.
3. Người phát triển đổi riêng mục đã duyệt từ `status: proposed` sang `status: approved`, review và commit hợp đồng công khai qua Git trước khi đề xuất. Hợp đồng bệnh viện phải được duyệt trong môi trường riêng. Khi tệp ứng viên đã được chỉnh sửa, CLI ghi đề xuất mới vào `*_proposals.yaml`. Chỉ chỉnh sửa `*_candidates.yaml`.
4. Khi đủ dữ liệu ngoài mẫu, truyền `--candidate-config configs/public/zenodo_candidates.yaml --candidate-name ridge_lag1` cho lệnh `challenger` của `bloodcast.flows`. Pipeline kiểm tra các cột trước khi chấm gate. Vượt gate mới được đăng ký chạy shadow với lịch sử hiệu chỉnh riêng. MLflow dùng `required_columns` để loại cột thừa và báo lỗi nếu thiếu cột. Chỉ thăng hạng khi có đủ `shadow_days` ngày có cả hai dự báo và số thực, với pinball trung bình của challenger không cao hơn champion. Vòng lặp hằng đêm không tự chọn lại biến.

### Diễn giải kết quả phát triển

Pinball trung bình Q10, Q50 và Q90 trước hiệu chỉnh là tiêu chí chính. Lasso, Ridge và ElasticNet chọn mức phạt bằng MSE trên các lần chia theo thời gian rồi ước lượng phân vị phần dư. Hồi quy phân vị tuyến tính và ba mô hình cây dự báo trực tiếp từng phân vị.

- Cả ba mô hình cây dùng tốc độ học 0,05, phạt L2 bằng 5 và tối đa 7 lá. HistGBDT và LightGBM dùng 100 vòng, tối thiểu 5 mẫu mỗi lá. [XGBoost 3.4.1](https://github.com/dmlc/xgboost/blob/v3.4.1/src/objective/quantile_obj.cu#L37-L69) làm trơn pinball bằng tích chập logistic và cập nhật một bước kiểu Newton trên hàm xấp xỉ bậc hai MM mỗi vòng. Nghiên cứu dùng 300 vòng để bù bước cập nhật nhỏ ở đuôi và [`min_child_weight=1`](https://xgboost.readthedocs.io/en/stable/parameter.html#parameters-for-tree-booster) vì ngưỡng này tính theo tổng trọng số Hessian, không đếm số quan sát.
- Trên Zenodo, độ chênh giữa ba mô hình cây chỉ 0,40% so với cây tốt nhất. Pinball trung bình của nhóm cây cao hơn nhóm tuyến tính 6,95%. Nhu cầu năm 2018 cao hơn 15,7% so với trung bình các dòng huấn luyện trước 2018 trong bảng 7 ngày. Lá cây dự báo hằng số ngoài miền đã chia, nên khó ngoại suy xu hướng tăng. Với các bộ biến đã chọn, nhóm ngày có `lastWeek_Usage` trên phân vị 75 đóng góp 36,6% chênh lệch ròng. Khi cả bảy mô hình chỉ dùng tổng tuần, tỷ lệ là 76,8%, và khi thêm tương tác ngày lễ là 82,6%. Các so sánh này chưa chứng minh nguyên nhân.
- Với hồng cầu, các mô hình cho kết quả gần nhau vì cả mô hình tuyến tính lẫn cây đều biểu diễn được từng nhóm ngày từ các cờ loại trừ nhau và nhóm tham chiếu. Thêm toàn bộ biến có thể khiến cây học nhiễu. Phần cuối notebook lựa chọn tính độ chênh và mức suy giảm trên dữ liệu riêng.

## So sánh chính sách trên năm phát triển 2018 (thiết kế cũ)

Từ thư mục gốc, dùng tệp Zenodo đã giải nén tại đường dẫn trong [cấu hình nguồn](../configs/public/zenodo_daily.yaml). Chọn thư mục kết quả **chưa tồn tại**. Lệnh này tạo kho MLflow cục bộ và một cơ sở dữ liệu SQLite riêng cho từng chính sách. Không đặt biến môi trường ghi đè kho MLflow hoặc thư mục vận hành.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export RUN_DIR="$HOME/Documents/Bloodcast-$(date +%Y%m%d-%H%M%S)"
.venv/bin/python -m bloodcast.ops.compare --output "$RUN_DIR"
cat "$RUN_DIR/comparison.csv"
```

Mỗi lượt dùng cùng cấu hình khởi tạo, lấy năm 2017 làm tham chiếu và phát lại năm 2018 theo ngày. Mô hình cố định vẫn cập nhật đầu vào và hiệu chỉnh khoảng. Chính sách định kỳ xét ứng viên sau 90 ngày kể từ lần xét trước. Hai phương án thích ứng còn xét khi số lần nhu cầu vượt cận trên đã hiển thị trong 28 ngày có điểm lần đầu đạt ngưỡng 4 hoặc 6. Các lượt xét do cảnh báo cách lần xét trước ít nhất 14 ngày và chỉ chạy khi không có ứng viên đang so sánh. Cả ba phương án cập nhật dùng chung gate và 14 cặp dự báo trước quyết định. Các ngưỡng này phục vụ thí nghiệm phát triển.

Trong mỗi thư mục con, `forecasts.csv` lưu các dự báo đã phát hành và dự báo thử, `events.csv` ghi quyết định, `scores.csv` đối chiếu dự báo chính với số thực sau khi kết thúc. Báo cáo tính cả ngày cuối nếu có số thực. Giám sát trực tuyến chỉ biết số thực đến ngày trước đó. Gate và shadow dùng pinball gốc. Cột `served_pinball`, độ phủ, độ rộng và số lần vượt cận trên dùng khoảng sau hiệu chỉnh.

Để xem một lượt chạy, mở API rồi chạy dashboard ở cửa sổ khác.

```bash
BLOODCAST_DB="$RUN_DIR/adaptive_4.db" .venv/bin/python -m uvicorn bloodcast.api:app --host 127.0.0.1 --port 8000
.venv/bin/python -m streamlit run src/bloodcast/dashboard.py --server.address 127.0.0.1
```

Dashboard mặc định kiểm tra dữ liệu mới mỗi 10 giây (`DASHBOARD_REFRESH`). Biểu đồ giữ nguyên khi dữ liệu và ngày hiện tại không đổi. Nếu nguồn là một lượt mô phỏng đã hoàn tất, dashboard vẫn hiển thị ngày lịch sử của lượt đó.

## Theo dõi nghiên cứu Zenodo 2018 (thiết kế cũ)

Dùng bản mã sạch và các thư viện trong `requirements.lock.txt`. Đặt `TRACKING` trỏ tới `mlflow-dev` (bàn làm việc của kỹ sư, không phải MLflow Production). Lệnh từ chối kho đã có thí nghiệm hoặc model Production. Lệnh so sánh chính sách cần thư mục mới và không cho phép ghi đè kho vận hành. Chỉ lệnh xuất kết quả mới kết nối kho đích.

```bash
TRACKING=http://127.0.0.1:5001   # mlflow-dev; địa chỉ thật xem docs/van-hanh.md
STUDY=$(mktemp -d)
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
.venv/bin/python tools/track_zenodo.py --tracking-uri "$TRACKING" --backtest
.venv/bin/python notebooks/freeze_predictors.py --tracking-uri "$TRACKING"
env -u MLFLOW_TRACKING_URI -u MLFLOW_REGISTRY_URI -u BLOODCAST_STORE_DIR \
  .venv/bin/python -m bloodcast.ops.compare --output "$STUDY/policies"
.venv/bin/python tools/track_zenodo.py --tracking-uri "$TRACKING" --policies "$STUDY/policies"
```

Trong MLflow, chọn **Model training** rồi mở **Experiments → zenodo-2018-policies → Runs → Views → Chính sách** hoặc **zenodo-2018-selection → Runs → Views → Chọn mô hình**. Chọn **Chart view** để so sánh điểm Pinball, độ phủ và độ rộng khoảng dự báo. Phần mô tả thí nghiệm có liên kết các thí nghiệm liên quan và số lần chạy hoàn tất, số lần có manifest. Dùng **Models** và **Model Registry** để xem bằng chứng huấn luyện, phiên bản và quyết định shadow theo từng môi trường.

Mục **Engineering workflows** trong mô tả thí nghiệm liên kết chọn mô hình, so sánh chính sách, vận hành Dev và vận hành Prod. Trong một lượt chạy, phần nhận xét liên kết phiên bản, quality gate và quyết định shadow khi có bằng chứng. **Chart view** hiển thị các chuỗi theo ngày. **Artifacts** có bảng ngày thực tế và sai số theo thứ trong tuần.

Mở `mlflow-dev` để xem các đường theo ngày. Nếu truy cập từ máy khác, dùng SSH tunnel như trong [README](../README.md).

Với kho đã có dữ liệu, xem trước cập nhật metadata bằng `.venv/bin/python tools/track_zenodo.py --tracking-uri "$TRACKING" --views`. Sau khi được duyệt, thêm `--apply-views` vào lệnh để cập nhật Views và mô tả thí nghiệm. Bước này giữ nguyên các lượt chạy, artifact và alias.

Lệnh tạo đề xuất Zenodo mặc định ghi các lần fit vào MLflow cục bộ tại `data/private_reports/.selection_tracking`. Chế độ `--validate` chỉ kiểm tra trên dữ liệu giả. Quy trình thử nghiệm chín mô hình và tái lập từ MLflow dùng kho riêng và giữ năm 2019 cho đánh giá cuối.

| Nhóm | Đơn vị so sánh |
|---|---|
| `backtest` | Một lần chạy tổng hợp chứa cấu hình, dự báo, bảng điểm và các lần đánh giá theo chuỗi, mô hình hoặc khoảng. |
| `screening`, `selection`, `enrichment` | Mỗi tổ hợp mô hình và đầu vào được tính một lần trong mỗi lượt nghiên cứu. Chạy với `--tracking-uri` bỏ qua bộ nhớ đệm, giữ nguyên báo cáo và danh sách ứng viên. Xem kiểm tra có điều kiện và khoảng bootstrap trong `evidence.json` của kết quả tương ứng. |
| `policies`, `versions` | So sánh chính sách và phiên bản theo ngày thực tế. Chấm ngoại tuyến cả ngày cuối cùng. Đối chiếu shadow trên cùng ngày với champion. Xuất lại cùng kết quả không tạo thêm lần chạy. |
| `gates` | Mỗi lần kiểm tra đã ghi nhận trong Prod hoặc Dev, kể cả lần bị loại trước khi đăng ký. Tỷ lệ chênh lệch dùng điểm đã làm tròn trong nhật ký. |

Trong **Artifacts**, mở `manifest.json` để kiểm tra SHA-256 của từng tệp. Mỗi lần đánh giá lưu cấu hình, dự báo theo ngày, số liệu, tham số và biểu đồ sai số nếu có dự báo điểm. `fold-models.zip` chứa mô hình đã fit và dữ liệu chấm điểm của từng mốc huấn luyện. `inputs.csv` lưu các biến và nhãn dùng để tạo các fold. Bản ghi khoảng dự báo dẫn tới hai lần chạy thành phần qua `component-runs.json`. Bản ghi huấn luyện vận hành dẫn tới gói mô hình MLflow qua `model.json`.

Mở `folds.json` trong gói ZIP để xác định mốc cắt, phạm vi dữ liệu và kiểu cột. Cài đúng phiên bản thư viện trước khi nạp mô hình. Chỉ giải tuần tự hóa các tệp pickle do lượt chạy tin cậy tạo ra. Kết quả chi tiết của nguồn riêng tư chỉ được ghi vào kho MLflow cục bộ hoặc tiếp tục theo luồng đã cấu hình riêng của bệnh viện.

Pinball càng thấp càng tốt. Coverage là tỷ lệ từ 0 đến 1. Điểm thô dùng các phân vị gốc, điểm phục vụ dùng cận đã hiệu chỉnh. Các lần chạy lại trên cùng dữ liệu chỉ kiểm tra khả năng tái lập. Không gộp chúng thành nhiều mẫu độc lập.
