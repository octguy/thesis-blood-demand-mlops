# Bloodcast học những ngày nào, khi nào cần học lại?

> Tài liệu này mô tả hai cấu hình học lại từ đầu, dùng trong nghiên cứu và trên AWS. Từ 30/12/2026, bản chạy tại máy (`configs/public/ops_zenodo_finetune2019.yaml`) tinh chỉnh LightGBM. Ở các phiên bản đó, `fit_method=fine_tuned` và `trees_added` là số cây học thêm; `training.csv` vẫn là toàn bộ lịch sử. Bản tinh chỉnh theo lịch từ bản đang dùng còn có `continues`, `new_from`, `new_until`, `new_days`, cho biết nó học tiếp từ phiên bản nào và những ngày nào. Bản được chọn trong lần so mô hình không có bốn trường này, vì nó học tiếp từ một bản chỉ dùng để so, không được đăng ký; công cụ kiểm chứng dựng lại chuỗi các bản đó từ dữ liệu.

**Bản đầu của năm 2018 học 702 ngày, bản đầu của năm 2019 học 1.067 ngày.** Trong [diễn tập 2018](../configs/public/ops_zenodo_rehearsal2018.yaml) và [cấu hình Production 2019](../configs/public/ops_zenodo_prod2019.yaml), cả bảy mô hình dùng toàn bộ lịch sử đủ điều kiện và khởi tạo lại khi học. Con số 90 xuất hiện ở hai việc khác nhau. Mức nền cập nhật hằng ngày từ tối đa 90 ngày trước. Lịch học lại cách nhau 90 ngày. Không có bước tiếp tục cập nhật trọng số cũ trong hai cấu hình.

## Từ tệp nguồn đến một phiên bản

[Zenodo 14651033](https://doi.org/10.5281/zenodo.14651033), CC BY 4.0, cung cấp nhu cầu tiểu cầu ở Nam Ninh, Trung Quốc. [Bộ đọc](../src/bloodcast/sources.py) dựng ngày từ 01/01/2016, chỉnh cách đánh dấu thứ, đối chiếu tháng và năm, rồi cộng D1 và D2 thành `platelet_total`, đơn vị túi. Hết 31/12/2019 có 1.461 ngày lịch và 1.460 dòng thật. Giới hạn đọc 1.096 và 1.461 dòng trong hai cấu hình chỉ là trần đọc nguồn.

Gọi $a$ là mốc học (`fit_as_of`) và $T$ là ngày quyết định (`day`). Với bản đầu và lần học theo lịch, $a=T$. Với ứng viên, $a$ có thể sớm hơn. [Hàm `_train`](../src/bloodcast/ops/daily.py) giữ các dòng đặc trưng có ngày $t<a$, có nhãn và không thuộc tập ngày đã điền hoặc bị loại khỏi chấm điểm. Đối với dữ liệu công khai này, kiểm đếm theo thứ tự sau.

1. Đếm ngày lịch từ đầu chuỗi đến hết $a-1$. Đếm riêng số dòng nguồn có nhu cầu thật trước $a$.
2. [Hàm tạo biến](../src/bloodcast/features.py) bỏ 29 ngày đầu theo quy tắc $\max(28,28+1)$ rồi bỏ các dòng còn thiếu đầu vào. Dòng học đầu là 30/01/2016. Những ngày đầu vẫn cung cấp lịch sử cho các biến trễ.
3. Bỏ nhãn không dùng được trong các dòng còn lại. Ngày 01/03/2019 không có trong nguồn. Khi được đánh dấu chưa biết, hệ thống dùng nhu cầu 22/02 để tiếp tục tính biến trễ, dùng thời tiết gần nhất đã có, bỏ ngày thiếu khỏi học và chấm. Không trừ ngày thiếu lần nữa từ số dòng thật.

| Mốc học | Ngày cuối nguồn và nhãn học | Ngày lịch | Dòng nguồn thật | Loại do đầu vào | Loại do nhãn | Dòng học |
|---|---|---:|---:|---:|---:|---:|
| 01/01/2018 | 31/12/2017 | 731 | 731 | 29 | 0 | 702 |
| 01/04/2018 | 31/03/2018 | 821 | 821 | 29 | 0 | 792 |
| 30/06/2018 | 29/06/2018 | 911 | 911 | 29 | 0 | 882 |
| 28/09/2018 | 27/09/2018 | 1.001 | 1.001 | 29 | 0 | 972 |
| 27/12/2018 | 26/12/2018 | 1.091 | 1.091 | 29 | 0 | 1.062 |
| 01/01/2019 | 31/12/2018 | 1.096 | 1.096 | 29 | 0 | 1.067 |
| 01/04/2019 | 31/03/2019 | 1.186 | 1.185 | 29 | 1 | 1.156 |
| 30/06/2019 | 29/06/2019 | 1.276 | 1.275 | 29 | 1 | 1.246 |
| 28/09/2019 | 27/09/2019 | 1.366 | 1.365 | 29 | 1 | 1.336 |
| 27/12/2019 | 26/12/2019 | 1.456 | 1.455 | 29 | 1 | 1.426 |

**Đọc trên MLflow.** Mở thí nghiệm `training`, chọn phiên bản trong `platelet-demand` và xem mô tả hoặc Parameters của lượt học. So `day` với `fit_as_of`. Đối chiếu `source_start`, `source_end`, `n_source` với `train_start`, `train_end`, `n_train`. Kiểm tra đẳng thức

$$
\text{history\_days}=\text{excluded\_features}+\text{excluded\_labels}+\text{n\_train}.
$$

`train_window=expanding` mô tả bảng đưa vào `fit`, `fit_method=from_scratch` mô tả cách tạo mô hình. [Registry](../src/bloodcast/ops/registry.py) lưu bảng đó trong `training.csv`. Xem thêm `configuration.json` (`excluded_dates` cho ngày điền hoặc không chấm), `parameters.json`, `manifest.json` và nguồn Zenodo trong Datasets. Mã DVC hoặc SHA-256 định danh bản nguồn của đêm quyết định, có thể bao gồm cả ngày sau mốc học của ứng viên. Datasets mô tả đoạn nguồn, còn `training.csv` cho biết chính xác từng dòng qua bộ lọc. Kho cũ thiếu các trường mới vẫn đọc được, không tự suy ra số đã loại.

### Lịch ứng viên

[Chính sách C](../src/bloodcast/ops/policies.py) so bảy cấu hình đã chốt khi cảnh báo mở (ít nhất 7 lần vượt cận trên đã phục vụ trong 28 ngày). Trên 28 ngày có điểm gần nhất, từng mô hình được dựng lại theo lịch của **từng ngày dự báo**, kể cả khi khoảng so sánh đi qua mốc học. Nếu cổng chặn một bản, bản được chấp nhận trước đó tiếp tục dự báo. Cổng so độ lệch tuyệt đối trung bình của ba phân vị gốc giữa hai bản trên 28 ngày lịch trước, ngưỡng khoảng 2,596 túi. Đó là phép kiểm tra mức thay đổi, có thể trùng dữ liệu học, không đo khả năng dự báo ngoài mẫu.

Ứng viên tốt hơn được đăng ký theo mốc của bản mà lịch cho phép dùng ở $T$, rồi chạy song song. Cần 28 cặp điểm thật mới quyết định thay, hòa thì giữ bản cũ. Nếu đến lịch giữa chừng, cả hai phía có thể học lại mà vẫn giữ các cặp đã chấm. Chẳng hạn, ngày 21/12/2018 so trên 23/11–20/12. Lasso được đề xuất với mốc 28/09, học đến 27/09 (972 dòng). Ngày 27/12 cả hồi quy phân vị đang dùng và Lasso đều học 1.062 dòng. Đến cuối năm chưa đủ 28 cặp.

Trong lượt phát lại 2019, cảnh báo ngày 23/08 dẫn đến so sánh trên 26/07–22/08. Lasso ứng viên vẫn dùng mốc 30/06, học 1.246 dòng đến hết 29/06. Ngày 20/09 Lasso thắng sau 28 cặp và được đưa vào dùng. Mốc kế tiếp là 28/09, tức chỉ 8 ngày sau khi đổi, vì lịch tính từ đầu năm.

### Các cửa sổ khác dùng để làm gì?

- **Tạo biến và đặt đích.** Tại ngày $t$, [cấu hình](../configs/public/zenodo_operations.yaml) dùng nhu cầu đến $t-1$, thời tiết hôm trước và lịch biết trước. Đặt $m_t$ bằng trung bình tối đa 90 ngày trước, tối thiểu 28. [Mô hình](../src/bloodcast/models.py) học $y_t-m_t$ và phát $\max(0,m_t+\hat d_{t,q})$. Dù hệ số cố định, dự báo vẫn thay đổi mỗi ngày. Với Ridge, Lasso và ElasticNet, `lookback_days: null` còn cho phép lấy phân vị sai số trên toàn bộ tập học.
- **Khởi động 112 ngày** từ 11/09 đến 31/12 năm trước. [Kiểm tra cuốn chiếu](../src/bloodcast/backtest.py) học hai lần vào 11/09 và 10/12, lần lượt 590 và 680 dòng cho diễn tập, 955 và 1.045 dòng cho Production. Các dự báo này mồi hiệu chỉnh và đo mức tham chiếu. Ngày 01/01 bắt đầu lịch mới và học lại cả những nhãn khởi động đã biết.
- **Hiệu chỉnh** dùng tối đa 56 điểm lệch đã biết, $\gamma=0$, để dịch hai cận của khoảng 80%. [Bước này](../src/bloodcast/ops/calibration.py) giữ nguyên trọng số và trung vị. So mô hình và chấm chạy thử dùng phân vị gốc.
- **Chọn mô hình và dò siêu tham số.** [Giao thức v2](giao-thuc-so-sanh.md) chọn nhóm biến và thử 12 cấu hình mỗi họ trên 2017, nhịp học 30 ngày. Năm 2018 chọn hồi quy phân vị làm bản đầu, [chọn nhịp](../reports/thesis_study/3_selected_cadence.yaml) và [ngưỡng](../reports/thesis_study/4_selected_thresholds.yaml). Trong các nhịp 1, 3, 7, 30, 90 ngày, chọn nhịp thưa nhất chưa thấy kém rõ so với nhịp tốt nhất. Nhịp 90 có điểm thấp nhất nhưng chỉ giảm 0,00086 túi so với giữ nguyên, khoảng 95% từ −0,01597 đến 0,01351. Mỗi lần học lại tạo đối tượng mới bằng `make_model` với cấu hình đã chọn. Ba mô hình tuyến tính dùng `GridSearchCV` với đúng một giá trị alpha trong cấu hình này. Không dò lại lưới 12 cấu hình.
- **Tinh chỉnh trọng số** bắt đầu từ trạng thái đã học rồi dùng dữ liệu mới để cập nhật tham số. Việc đổi họ mô hình, điều chỉnh khoảng, đổi siêu tham số hay khởi tạo lại với cùng hạt giống đều không chứng minh đã học tiếp.

## Bằng chứng đã khóa về độ dài lịch sử

Pinball ở đây là trung bình điểm phạt ba phân vị 0,1, 0,5 và 0,9, tính bằng túi. Mức giảm dương có lợi. Đọc [kết quả T4 và T5](ket-qua-kiem-tra-do-ben.md) cùng [bảng các phép chính](../reports/thesis_study/robustness/stars/comparisons.csv).

**[T4](../reports/thesis_study/robustness/T4/comparisons.csv)** bắt đầu với 337 nhãn của 2016 rồi chạy liên tục 2017–2019, không khởi động lại mỗi tháng 1. Gộp 729 ngày có điểm của 2018–2019 và lấy trung bình bảy mô hình khởi đầu, sau chỉnh khoảng, học lại toàn lịch sử mỗi 90 ngày (B) giảm 0,101 [0,056 đến 0,148] so với chỉ học 337 ngày lịch gần nhất. Đây là đối chiếu mô tả. Giữ thêm năm cũ cho nhiều ví dụ về lịch, lễ và các mức nhu cầu hiếm, nhưng T4 không xác định cơ chế. Trong các phép chính, B so với giữ nguyên có hiệu chỉnh (S2) giảm 0,012 [−0,022 đến 0,043], C so với B giảm 0,008 [−0,036 đến 0,052]. Cả hai có $p_{Holm}=1$. Tuổi mô hình đi cùng năm lịch. T4 chỉ đếm lượt cổng sẽ chặn.

**[T5](../reports/thesis_study/robustness/T5/comparisons.csv)** xét hồi quy phân vị và LightGBM trước chỉnh khoảng. So với giữ nguyên, học lại mỗi 90 ngày giảm 0,092 [0,039 đến 0,152] khi dự báo thẳng, còn −0,007 [−0,026 đến 0,005] khi có mức nền. Hiệu của hai mức giảm là 0,100 [0,049 đến 0,161], $p_{Holm}=0,00564$. Kết quả phù hợp với giả thuyết mức nền hằng ngày hấp thụ một phần thay đổi. Siêu tham số được dò cho đích lệch nên phép này không dùng để xếp hạng hai đích. Cả T4 và T5 đều chưa thử học tiếp trọng số.

## Thử riêng bốn cách cập nhật cùng một LSTM

Đây là phép thăm dò hồi cứu trên cùng chuỗi công khai. LSTM chỉ dùng trong nghiên cứu, nằm ngoài nhóm bảy mô hình vận hành. Hai năm đều đã được xem trước. [Chương trình](../tools/run_lstm_updates.py) dùng lại [biến và cách xếp chuỗi G15](../tools/gaps_e_models.py), [cấu hình LSTM thắng trên 2017](../reports/thesis_study/gaps/E/grid.csv) và 10 hạt 42–51. Mạng một lớp, 8 nút, 14 bước, ba đầu ra, dự báo thẳng, tối ưu pinball. Cố định 19 lượt học từ đầu với Adam 0,01, tương ứng trung vị [50 số lượt của cấu hình 3 trên 2017](../reports/thesis_study/gaps/E/fits.csv). Mỗi lượt dùng một lô đủ các nhãn hợp lệ. Khác [G15](ket-qua-bo-sung-E.md), ở đây không chọn lại số lượt theo 56 nhãn cuối, không khởi động hiệu chỉnh và không so với C.

Mỗi năm bắt đầu lại ngày 01/01. Chấm dự báo trước một ngày với đầu vào cập nhật hằng ngày. Các lần cập nhật trong năm trùng bốn mốc sau 01/01 trong bảng trên. Khi học từ đầu, ước lượng chuẩn hóa đầu vào và đích chỉ trên dòng học. Sắp các phân vị và chặn dưới ở 0 cho từng mạng, sau đó lấy trung bình mười mạng theo từng phân vị.

| Cách | Ngày 01/01 | Mỗi lần cập nhật |
|---|---|---|
| Giữ nguyên (`fixed`) | Học toàn bộ | Không thay trọng số hay chuẩn hóa |
| Học lại toàn bộ (`full`) | Dùng chung bản đầu với `fixed` | Khởi tạo lại và học toàn lịch sử |
| Học lại 337 ngày (`window`) | Học 337 ngày gần nhất | Khởi tạo lại trên 337 ngày lịch trước mốc, có 336 nhãn nếu chứa 01/03/2019 |
| Tinh chỉnh (`continue`) | Sao chép độc lập bản đầu của `fixed` | Giữ trọng số mạng và đầu ra, giữ chuẩn hóa, tạo lại Adam với bước 0,001 và cập nhật cả hai lớp 10 lượt trên 89–90 nhãn mới |

Giới hạn cửa sổ áp dụng cho **ngày của nhãn**. Chuỗi đầu vào có thể dùng lịch sử sớm hơn để tính độ trễ. Ngày $t$ chỉ thấy chuỗi kết thúc tại dòng biến của $t$. Các dự báo trong khối được tính cùng lúc nhưng không truyền trạng thái giữa các ví dụ. Ví dụ ngày 02/04 được dùng số 01/04 làm biến trễ, dự báo 01/04 không được dùng số đó. Không có bước cập nhật bằng nhãn trong khối trước lần học tiếp theo.

### Điểm trước chỉnh khoảng

| Năm | Cách | Pinball ↓ | MAE ↓ | Độ phủ 80% | Độ rộng | Ngày vượt cận trên |
|---|---|---:|---:|---:|---:|---:|
| 2018 · 365 ngày | Giữ nguyên | 4,4434 | 13,09 | 73,2% | 35,96 | 84 |
| | Toàn bộ | 4,3457 | 12,90 | 74,2% | 36,21 | 76 |
| | 337 ngày | 4,4606 | 13,15 | 67,9% | 31,64 | 79 |
| | Tinh chỉnh | 4,3058 | 12,77 | 74,0% | 36,24 | 76 |
| 2019 · 364 ngày | Giữ nguyên | 6,1464 | 17,20 | 64,3% | 36,50 | 116 |
| | Toàn bộ | 5,8524 | 16,55 | 67,9% | 37,87 | 102 |
| | 337 ngày | 5,3323 | 15,60 | 72,0% | 36,33 | 76 |
| | Tinh chỉnh | 5,8486 | 16,45 | 67,0% | 37,54 | 106 |

**So theo cặp.** Với cùng ngày có nhãn, lấy pinball của mốc đối chiếu trừ pinball của cách thử. Dùng [lấy mẫu lại theo khối](../tools/run_robustness_study.py) 10.000 lần, khối 14 ngày liền, không nối qua ngày thiếu hoặc qua năm. Lấy riêng từng năm, gộp theo số ngày, báo phân vị 2,5% và 97,5%. Bảng sau xét cả năm và riêng từ 01/04 vì ba cách dùng chung bản đầu trong 90 ngày đầu năm. Khoảng mô tả chưa hiệu chỉnh cho nhiều phép so, có điều kiện trên bộ mạng đã học. Mười hạt không tạo thêm mười chuỗi độc lập.

| Cách thử so với mốc | 729 ngày | 550 ngày từ lần cập nhật đầu |
|---|---:|---:|
| Toàn bộ so với giữ nguyên | 0,196 [0,097 đến 0,299] | 0,259 [0,134 đến 0,377] |
| 337 ngày so với toàn bộ | 0,202 [0,019 đến 0,388] | 0,240 [0,053 đến 0,473] |
| Tinh chỉnh so với giữ nguyên | 0,218 [0,127 đến 0,317] | 0,288 [0,197 đến 0,382] |
| Tinh chỉnh so với toàn bộ | 0,022 [0,006 đến 0,044] | 0,029 [0,009 đến 0,058] |

**Điểm bất lợi.** Lợi thế của cửa sổ 337 ngày đổi chiều giữa hai năm. Khi tăng khối lên 28 ngày, khoảng gộp cho 337 ngày so với toàn bộ chứa 0 [−0,036 đến 0,417]. Kết quả khác T4 vì họ mô hình, đích, cách khởi động và hiệu chỉnh đều khác. Tinh chỉnh giảm pinball so với học lại toàn bộ ở 9/10 hạt riêng năm 2018 và chỉ 5/10 năm 2019. Năm 2019 chênh lệch trung bình của hai tổ hợp chỉ 0,00375 túi, trong khi số ngày vượt cận trên tăng từ 102 lên 106. Cả bốn cách đều có độ phủ dưới 80% ở cả hai năm.

**Chi phí.** Tính riêng 80 lượt cập nhật sau lần đầu (2 năm × 4 mốc × 10 hạt), tổng số dòng nhãn qua mỗi lượt học nhân số vòng là 88.720 × 19 = 1.685.680 cho toàn bộ, 26.920 × 19 = 511.480 cho cửa sổ, 7.190 × 10 = 71.900 cho tinh chỉnh và 0 cho giữ nguyên. Trong lượt đo đầu trên CPU aarch64 dùng một luồng, trung vị thời gian học cho một mạng tại một mốc lần lượt khoảng 1,216 giây, 0,330 giây và 0,062 giây cho ba cách cập nhật. Đây là thời gian thực trên máy dùng chung, gồm chuẩn bị lô học, không gồm tạo biến, dự báo, đăng ký hoặc kiểm tra chất lượng. Không dùng các thời gian này để cam kết tốc độ vận hành.

### Quyết định nào đáng thử tiếp?

- **Giữ nguyên** là mốc chi phí thấp khi mức nền và hiệu chỉnh vẫn theo kịp. Đo sai số, độ phủ và số lần vượt cận theo từng giai đoạn. T4 chưa cho thấy B hơn rõ S2.
- **Học lại toàn bộ** phù hợp với kho nhỏ hiện tại. T4 ủng hộ giữ lịch sử dài hơn 337 ngày trong bảy họ đã thử. Cách này cũng cho phép tái tạo từ dữ liệu đã sửa mà không kế thừa trọng số chịu ảnh hưởng của nhãn sai.
- **Cửa sổ ngắn** đáng thử khi dữ liệu cũ mất tính đại diện hoặc chi phí tăng mạnh. Chọn độ dài trên giai đoạn trước, kiểm tra lại qua đủ mùa và ngày lễ. Không chọn 337 chỉ vì điểm năm 2019 của LSTM.
- **Tinh chỉnh** đáng thử với mô hình cho phép nạp trọng số khi học lại từ đầu tốn kém. Phép thử này thay đồng thời số lượt, tốc độ học, tập nhãn và chuẩn hóa so với học lại. Chưa tách được riêng tác dụng của khởi tạo bằng trọng số cũ. Chưa kiểm tra quên mẫu cũ, hiệu chỉnh lại hay phục hồi khi dữ liệu bị sửa. Trước khi cân nhắc vận hành cần khóa quy tắc trên giai đoạn phát triển, kiểm tra cuốn chiếu ngoài mẫu, so cả hai đuôi, độ phủ, độ rộng và chi phí, rồi chạy song song với bản có thể quay lui. Không bổ sung chính sách tinh chỉnh vào Production.

## Tái lập trên dữ liệu công khai

Từ thư mục gốc với môi trường Python 3.12 của dự án và tệp theo [hướng dẫn lấy dữ liệu](tai-lap.md). SHA-256 của CSV phải bằng `31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4`. Chương trình kiểm tra mã băm và lịch qua [bộ đọc dùng cho các phép bổ sung](../tools/run_gaps_b.py). Cài phần phụ thuộc nghiên cứu vào thư mục tạm ngoài kho.

```bash
PY=python
SOURCE='data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv'
WORK=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="src:$WORK/deps"
"$PY" -m pip install --target "$WORK/deps" --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.9.1+cpu
"$PY" -m pip install --target "$WORK/deps" --no-deps sympy==1.14.0 mpmath==1.3.0
"$PY" tools/run_lstm_updates.py --source "$SOURCE" --work "$WORK/a"
"$PY" tools/run_lstm_updates.py --source "$SOURCE" --work "$WORK/b"
cmp "$WORK/a/daily.csv" "$WORK/b/daily.csv"
cmp "$WORK/a/paired.csv" "$WORK/b/paired.csv"
"$PY" -m pytest -q -p no:cacheprovider tests/test_lstm_updates.py \
  tests/test_policies.py::test_every_version_keeps_the_evidence_of_the_first \
  tests/test_policies.py::test_scheduled_refits_exactly_on_the_calendar_and_trains_on_every_scored_day \
  tests/test_policies.py::test_older_training_runs_keep_their_record_without_inventing_missing_counts
```

Mỗi thư mục kết quả phải mới. `daily.csv` chứa 2.916 dòng đã chấm, `scores.csv` có 8 dòng, `seeds.csv` có 80 điểm từng mạng, `paired.csv` có 6 cặp cho từng năm và hai đoạn gộp, gồm cả khối 7 và 28 ngày. `fits.csv` ghi 280 lần học thật kèm số dòng và thời gian, trong đó 20 bản đầu được dùng chung ghi một lần dưới tên `fixed`. [Kiểm thử](../tests/test_lstm_updates.py) thay nhu cầu và thời tiết từ ngày dự báo trở đi, kiểm tra các dự báo đến hết ngày đó không đổi, kiểm tra loại ngày thiếu và xác nhận tham số được giữ rồi cập nhật.

### Đối chiếu lịch học mà không cần máy chủ MLflow

Lệnh sau dùng lại biến môi trường trên. Với mỗi mốc, dựng lại từ tệp chỉ đọc đến hết ngày trước mốc, so cả bảng học lẫn đầu vào ngày dự báo với bản dựng từ cả năm. Các mốc khởi động dùng cùng bộ lọc nhãn như hai năm công khai không có ngày thiếu trong đoạn khởi động.

```bash
"$PY" - "$SOURCE" <<'PY'
import sys
from pathlib import Path
from types import SimpleNamespace
import pandas as pd
import yaml
from bloodcast import sources
from bloodcast.ops import daily, evidence
from bloodcast.pipeline import _resolve_config

for name in ("rehearsal2018", "prod2019"):
    ops = yaml.safe_load(Path(f"configs/public/ops_zenodo_{name}.yaml").read_text())
    pcfg = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text()))
    target = ops["target_series"]

    def load(n):
        data = sources.load({**pcfg["source"], "path": sys.argv[1], "nrows": n})
        total, gaps, frame = daily._demand_frame(data, target, pcfg["features"])
        return SimpleNamespace(ops=ops, pcfg=pcfg, total=total, imputed=gaps, frame=frame,
                               source_rows=daily._source_rows(data, target, []))

    ctx = load(ops["source_nrows"])
    for period in ("initial_validation", "simulation"):
        for a in pd.date_range(ops[period]["start"], ops[period]["end"], freq="90D"):
            train = daily._train(ctx, a)
            meta = evidence.fit_params(ctx, a, train)
            prefix = load(meta["n_source"])
            pd.testing.assert_frame_equal(train, daily._train(prefix, a), check_exact=True)
            pd.testing.assert_frame_equal(ctx.frame.loc[[a]].drop(columns="y"),
                                          prefix.frame.loc[[a]].drop(columns="y"), check_exact=True)
            assert meta == evidence.fit_params(prefix, a, train)
            print(a.date(), train.index[0].date(), train.index[-1].date(), len(train), meta)
PY
```
