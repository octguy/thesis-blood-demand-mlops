# Dự báo ngày mai, 7 ngày và 30 ngày tới

Tối ngày D, thẻ chính vẫn báo nhu cầu ngày mai (D+1). Hai tổng bên dưới cùng bắt đầu từ ngày đó, lần lượt kết thúc vào D+7 và D+30. **Kỳ 30 ngày luôn gồm đúng 30 ngày liên tiếp**, dịch một ngày sau mỗi đêm, không theo tháng dương lịch. Ví dụ, tối 30/12/2019, hai kỳ là 31/12–06/01 và 31/12–29/01. Bấm **Xem dự báo từng ngày** để xem đủ 30 ngày. Đây là nhu cầu dự kiến, không phải số lượng cần đặt hàng.

## Cách tính

- Ngày đầu lấy đúng số túi hiển thị từ mô hình đang phục vụ, kể cả quy tắc làm tròn theo khoảng đã hiệu chỉnh. Ngày 2–30 lấy trung bình cùng thứ của 8 tuần trước, làm tròn đến túi. Cách này giữ nhịp tuần, giảm ảnh hưởng của một tuần bất thường và không cần dự đoán thời tiết hay đưa dự báo hôm trước làm đầu vào. Bỏ ngày điền tạm. Nếu bất kỳ thứ nào có dưới 4 quan sát thật thì chỉ hiện thẻ một ngày.
- Tổng bằng tổng các số người dùng nhìn thấy. Với mỗi độ dài kỳ, lấy sai số tuyệt đối của **tổng đã phát hành** so với tổng thực tế của các kỳ nằm trọn trong 365 ngày đến hết D. Bỏ cả kỳ nếu thiếu dù chỉ một số thực tế. Khi có ít nhất 60 sai số, lấy số nhỏ thứ $\lceil 0{,}8(m+1)\rceil$ trong $m$ sai số làm bán kính quanh tổng, chặn cận dưới tại 0. Trước đó chỉ báo điểm. Không cộng các phân vị ngày.
- Mỗi đêm ghi một bản vào `night_details.outlook` trong cùng giao dịch với dự báo ngày mai. `GET /snapshot` trả `outlook.first`, `daily` và `periods` theo khóa `7`, `30`. Mỗi kỳ có ngày cuối, tổng, số kỳ hiệu chỉnh và hai cận khi đủ dữ liệu. Xem lại ngày cũ dùng bản đã ghi. Kho cũ vẫn đọc được, lần mở ghi tiếp theo thêm cột rỗng cho các đêm cũ. Không tính hồi tố. Các cảnh báo, chọn mô hình và chấm điểm một ngày giữ nguyên.

## Đánh giá thăm dò trên dữ liệu công khai

Nguồn [Zenodo 14651033](https://doi.org/10.5281/zenodo.14651033) (CC BY 4.0), tổng tiểu cầu D1 + D2 tại Nam Ninh, từ 01/01/2016 đến 31/12/2019. Chạy lại 365 đêm dự báo cho năm 2019 bằng `daily.run_day` với cấu hình công khai hiện hành, mỗi lần cắt cả nhu cầu lẫn thời tiết tại D. Mốc so sánh giữ nguyên trung bình các số thực có trong 7 ngày đến hết D cho từng ngày tới, chưa làm tròn. Hai cách được chấm trên cùng các kỳ đủ số. Bỏ các kỳ chứa 01/03/2019 bị thiếu hoặc kết thúc sau 31/12/2019.

| Kỳ | Ngày chốt D đầu – cuối | Số mốc | MAE tổng (túi/kỳ) | Mốc so sánh | MAE từng ngày (túi/ngày) | Mốc so sánh |
|---|---|---:|---:|---:|---:|---:|
| 7 ngày | 31/12/2018 – 24/12/2019 | 352 | 79,39 | 81,50 | 17,13 | 17,16 |
| 30 ngày | 31/12/2018 – 01/12/2019 | 306 | 264,10 | 293,47 | 16,54 | 17,29 |

MAE tổng là trung bình độ lệch tuyệt đối giữa hai tổng. MAE từng ngày tính trên mọi cặp ngày chốt và ngày đích trong các kỳ trên. Sai số từng ngày trong kỳ 7 ngày gần như ngang nhau. Chênh lệch rõ hơn về số túi ở tổng 30 ngày.

| Kỳ | Ngày chốt đầu có khoảng | Tổng thực nằm trong khoảng | Độ phủ | Độ rộng trung bình (túi) |
|---|---|---:|---:|---:|
| 7 ngày | 14/03/2019 | 246/286 | 86,0% | 276,25 |
| 30 ngày | 29/04/2019 | 172/217 | 79,3% | 737,52 |

Các kỳ chồng lấn, nên hàng trăm mốc không phải hàng trăm mẫu độc lập. Mục tiêu 80% không bảo đảm cho từng kỳ. Từ ngày thứ hai, mẫu tuần lặp lại có thể bỏ lỡ dịp lễ hoặc thay đổi đột ngột. Các cửa sổ và ngưỡng trên là lựa chọn thực dụng. Năm 2019 đã được xem trước. Đây là thử nghiệm bổ sung, tách khỏi nghiên cứu đã khóa (`study_protocol`), chưa đủ căn cứ kết luận phương pháp tốt hơn ở nơi khác.

## Chạy lại từ thư mục gốc

Dùng môi trường Python của dự án và đường dẫn tới CSV công khai. Thư mục kết quả phải mới. Lệnh tạo kho SQLite, MLflow cục bộ và hai tệp `7.csv`, `30.csv` theo từng ngày chốt. Lần chạy được đánh dấu phát triển, không dùng để niêm phong kết quả.

```bash
export PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
CSV='data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv'
WORK="$(mktemp -d)/outlook"
python tools/backtest_outlook.py "$CSV" "$WORK"
python -m pytest -q tests/test_outlook.py tests/test_growing_data.py::test_nights_fed_day_by_day_equal_the_replay_of_the_whole_file
```

Để xem kết quả, chạy API và trang ở hai cửa sổ cùng dùng `PYTHONPATH=src`. Dùng đường dẫn vừa tạo cho `WORK` ở cửa sổ API.

```bash
BLOODCAST_STORE_URL='' BLOODCAST_DB="$WORK/prod_zenodo_2019.db" python -m uvicorn bloodcast.api:app --host 127.0.0.1
BLOODCAST_API_URL=http://127.0.0.1:8000 python -m streamlit run src/bloodcast/dashboard.py --server.address 127.0.0.1
```

## Thử nghiệm ba mô hình riêng trong lượt chạy đêm

Mục 7.7 của [khóa luận](../report/bao-cao.pdf) so sánh các cách tính tổng nhu cầu của 7 và 30 ngày trên cùng các kỳ đủ dữ liệu. Trên giao diện, chọn **Mô hình riêng cho 1, 7 và 30 ngày** để xem tổng trực tiếp, mức thấp – cao và Champion của từng tầm. Mở **Xem quyết định và dự báo từng ngày** để xem dữ liệu huấn luyện, từng Challenger đang chạy, dự báo riêng, hạng trên tập kiểm tra và kết quả mỗi lần xét. Danh sách ba cấu hình có MAE thấp nhất chỉ để tham khảo, có thể khác danh sách chạy thử. Thẻ ngày mai và mô phỏng vận động hiến vẫn dùng dự báo hiện hành. Chế độ này chỉ áp dụng cho tổng tiểu cầu Zenodo, tắt mặc định và không chạy trong giao thức nghiên cứu đã khóa.

### Chạy lại và mở demo

Dùng môi trường Python của dự án từ thư mục gốc. Ghi toàn bộ kho phát lại, MLflow và kết quả trung gian ra thư mục mới. Có thể dùng trực tiếp biến WORK với lệnh chạy API và giao diện ở phần trên.

```bash
export PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
CSV='data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv'
RUN="$(mktemp -d)"
WORK="$RUN/replay"
python tools/backtest_outlook.py "$CSV" "$WORK" --multi-horizon
for workers in 3 1; do
  python tools/backtest_horizons.py "$CSV" "$WORK/prod_zenodo_2019.db" "$RUN/w$workers" --workers "$workers"
done
for f in summary.csv paired.csv events.json scores.csv weekly.csv windows.csv challengers.csv august_shortlist.csv; do
  cmp "$RUN/w3/$f" "$RUN/w1/$f"
  cmp "$RUN/w3/$f" "reports/thesis_study/exploratory/horizons/$f"
done
```

Với kho thử riêng, đặt `multi_horizon: true` ở cấp cao nhất của cấu hình vận hành công khai có `policy`. Không dùng chung kho này với bản đã khóa. Sau khi nhận và kiểm tra dữ liệu, `daily.run_day` gọi ba nhánh trong cùng giao dịch ghi dự báo. Chỉ luồng chính ghi kho. API và lịch sử phát lại đọc `outlook.adaptive.periods` theo khóa `1`, `7`, `30`. Nếu không đủ dữ liệu cho cách tính cùng thứ, không phát hành kế hoạch. Nếu một nhánh riêng bị lỗi, kế hoạch dùng tổng hiện hành cho tầm đó, ghi mã lỗi và giữ trạng thái cũ. Nhánh lỗi không được tính là một kỳ thử thành công.

**Xem quyết định trên dữ liệu phát lại.** Ngày 18/08/2019, mở tầm 7 ngày để xem năm ứng viên hạng 1, 2, 9, 12 và 3. Ngày 29/09, chỉ Huber hạng 12 được chạy thêm. Ngày 20/10, xem kết quả lần hai trên 57 kỳ. Ngày 16/06 và 19/11, hệ thống chuyển riêng nhánh tuần về Huber theo lịch. Lần sau hủy cả năm ứng viên đang thử. Xem [từng ứng viên](../reports/thesis_study/exploratory/horizons/challengers.csv) và [nhật ký quyết định](../reports/thesis_study/exploratory/horizons/events.json).

### Cách hệ thống đề xuất

- **Dữ liệu.** Mỗi dòng ứng với ngày đầu kỳ. Nhãn bằng tổng thực tế của cả kỳ. Tại thời điểm huấn luyện, loại kỳ chưa kết thúc và kỳ có ngày thiếu. Chỉ dùng đặc trưng lịch và nhu cầu có trước khi dự báo. Mốc chuẩn là trung bình 90 ngày trước đó, cần ít nhất 75 quan sát, chặn dưới ở 1. Các độ trễ và trung bình được biểu diễn theo mức lệch tương đối so với mốc chuẩn, thay độ lệch thiếu bằng 0. Biến đích là tổng chia cho tích của mốc chuẩn và số ngày, rồi trừ 1.
- **Danh sách.** Ba bộ đặc trưng theo thứ, gần đây và xu hướng kết hợp với Huber (SGD), Ridge, cây quyết định và toàn bộ lịch sử hoặc 90, 180, 337, 365 ngày lịch gần nhất. Trong 45 cấu hình có bản huấn luyện lại của Champion. Cửa sổ 90 ngày có tối đa 61 nhãn của tổng 30 ngày nên yêu cầu ít nhất 60 nhãn, các cửa sổ khác cần 90. Bỏ cấu hình thiếu nhãn ở bất kỳ khối kiểm tra nào. Riêng Champion Huber có thêm Fine-tuning 5 vòng trên nhãn mới từ trọng số đang dùng. Huấn luyện mới Huber dùng 30 vòng. Đây là danh sách giới hạn trong mã nguồn. Thêm họ mô hình cần triển khai cả huấn luyện lẫn suy luận và kiểm thử trước khi thêm vào danh sách.
- **Kích hoạt.** Sau 90 ngày hoặc sau ít nhất 56 ngày nếu MAE 28 kỳ tăng trên 25% so với 28 kỳ trước của cùng phiên bản. Khi có họ mô hình mới, nhánh xét lại danh sách. Khi sai số tăng, hệ thống ghi cả thống kê KS và độ nhạy theo đặc trưng bằng cách thay từng cột với dữ liệu lùi 52 tuần. Tín hiệu này giúp chẩn đoán, không tự quyết định thay mô hình.
- **Xếp hạng.** Sau khi ghi dự báo, trong tối đa 365 ngày gần nhất, lấy các mốc sau ngày huấn luyện Champion đã có đủ nhãn. Chọn sáu khối, mỗi khối 14 mốc, đặt đều từ đầu đến cuối danh sách. Huấn luyện tại đầu mỗi khối bằng những nhãn đã biết. Nếu thiếu 84 mốc thì bỏ lượt xét. Chỉ cấu hình có MAE thấp hơn Champion trên 1% mới đủ điều kiện. Chọn cấu hình dẫn đầu trước. Sau đó mỗi lượt ưu tiên cấu hình có nhiều yếu tố chưa xuất hiện trong nhóm nhất, tính một điểm cho từng yếu tố mới trong ba yếu tố là họ mô hình, bộ đặc trưng và cửa sổ. Bằng điểm thì theo hạng MAE. Nếu thiếu nhãn để huấn luyện tại thời điểm xét, bỏ qua cấu hình đó. Tối đa năm Challenger mỗi tầm bắt đầu từ đêm sau.
- **Hai đối chứng.** Mỗi đêm ghi thêm dự báo của Huber dùng bộ đặc trưng gần đây, huấn luyện lại trên toàn bộ lịch sử mỗi 90 ngày. So sánh trên cùng các kỳ với cả Champion và Huber theo lịch. Lưu sai số có dấu bằng dự báo trừ thực tế. Khi nâng cấp kho, bỏ các cặp thử chưa có đối chứng, giữ những dự báo đã phát hành.
- **Điều kiện thay Champion.** Cần ít nhất 28 kỳ hoàn tất cho tầm 1 và 7 ngày, 60 kỳ cho tầm 30 ngày, đồng thời có ít nhất sáu kỳ không chồng lấn. Luôn lấy kỳ đầu rồi lấy kỳ kế tiếp bắt đầu sau khi kỳ trước kết thúc. Với dữ liệu liên tục, cần ít nhất 28, 36 và 151 mốc tương ứng. Trên mọi kỳ ghép cặp, MAE phải thấp hơn cả hai đối chứng trên 1% và trị tuyệt đối của sai số trung bình không cao hơn đối chứng nào. Trên các kỳ không chồng lấn, lấy mẫu lại theo cặp 10.000 lần với hạt giống 42. Với $K$ ứng viên lúc mở đợt, phân vị $1-0{,}05/(4K)$ của MAE Challenger trừ MAE đối chứng phải âm ở cả hai phép so. Hệ số 4 tính hai đối chứng và tối đa hai lần xét. Với năm ứng viên dùng phân vị 99,75% ở cả hai lần. Đây là cách sàng lọc thăm dò trong từng đợt. Các kỳ tách rời vẫn có thể phụ thuộc theo thời gian.
- **Quyết định.** Nếu nhiều ứng viên đạt hết các điều kiện, chỉ chọn ứng viên có MAE chạy thử thấp nhất, hòa thì ưu tiên hạng ban đầu. Khi chưa có ai đạt, chỉ giữ ứng viên có MAE thấp hơn cả hai đối chứng để chạy thêm một lần. Chờ thêm ít nhất $\max(14,3h)$ kỳ đủ nhãn và có tổng cộng chín kỳ không chồng lấn. Lần hai xét trên toàn bộ số kỳ tích lũy, tối thiểu 42, 57, 241 mốc tương ứng với 1, 7, 30 ngày nếu dữ liệu liên tục. Hết lần hai thì chọn hoặc loại. Không mở đợt khác khi còn ứng viên.
- **Ghi nhận.** Các dự báo chạy thử trong `outlook.adaptive.periods[h].challengers` cùng dùng một mốc dữ liệu. Trường `rank` xác định ứng viên trong đợt. `verdict.outcomes` ghi kiểm tra MAE, độ lệch và độ bất định từng ứng viên. Giữ các trường `challenger` và `shadow_total` cho ứng viên đầu danh sách. Khi xem nhiều ứng viên cần dùng giao diện hỗ trợ danh sách quyết định. Một ứng viên dự báo lỗi sẽ bị dừng riêng. Giao diện cũng đọc được các đợt một ứng viên đã lưu.
- **Tự động quay về Huber theo lịch.** Mỗi đêm chia các kỳ vừa chấm của cùng Champion thành hai nhóm liên tiếp, mỗi nhóm gồm 14 kỳ cho tầm 1 và 7 ngày hoặc 30 kỳ cho tầm 30 ngày. Nếu MAE cao hơn Huber theo lịch trên 10% ở cả hai nhóm, dùng Huber theo lịch ngay cho lần phát hành này, hủy mọi Challenger và bắt đầu theo dõi lại. Quy tắc này ưu tiên hơn việc thay bằng Challenger. Khi tạm dừng tự động, tiếp tục ghi sai số và dự báo nhưng không huấn luyện lại, mở thử nghiệm hoặc đổi mô hình. Tìm kiếm thất bại không thu hồi dự báo đã ghi.
- **Đối chiếu.** So sánh mô hình bằng tổng trực tiếp đã làm tròn. Khi tổng dài hạn nhỏ hơn tổng ngắn hạn, tăng tổng dài lên bằng tổng ngắn. Phân bổ chênh lệch cho ngày 2–7 và 8–30 theo tỷ trọng dự báo cùng thứ, dùng tỷ trọng đều nếu toàn bộ bằng 0. Ước lượng khoảng 80% từ sai số của tổng đã phát hành, tối thiểu 60 kỳ hoàn tất trong 365 ngày. Các vị trí trong biểu đồ ngày sau ngày đầu là lượng phân bổ.
- **Lưu vết.** Phiên bản, tham số dạng số, trạng thái chạy song song, sai số và Champion liền trước nằm trong `state.horizons` của kho vận hành. Đây là trạng thái riêng của thử nghiệm, chưa có alias MLflow riêng. Kết quả tìm kiếm xuất hiện trong kế hoạch tiếp theo. Có thể gọi `bloodcast.ops.horizons.rollback(store, 7, operator=..., reason=...)` trên kho thử để khôi phục riêng Champion tuần và hủy mọi Challenger của tuần. Không sửa dự báo đã công bố.

### Đọc kết quả

Ba chính sách tự chọn dùng cùng dữ liệu. Cách [chỉ so với Champion](../reports/thesis_study/exploratory/horizons/single_control.csv) xét toàn bộ lịch sử hoặc 337 ngày, xếp hạng trên ba khối 14 mốc liền nhau và chỉ yêu cầu giảm MAE trên 1% so với Champion. Cách [một Challenger với hai đối chứng](../reports/thesis_study/exploratory/horizons/one_challenger.csv) chọn một ứng viên, kiểm tra một lần bằng phân vị 95% trên 2.000 mẫu lại. Hai bảng lấy từ các dòng `adaptive` của `scores.csv` tại commit `5ffb136` và `035576e`, lần lượt đổi giá trị cột `mode` thành `single_control` và `one_challenger`. Chương trình chỉ đọc các dòng này sau khi đã phát hành đủ 365 đêm, kiểm tra từng ngày, tầm và giá trị thực tế rồi tính lại sai số.

Cách nhiều Challenger (`adaptive`) có 21 lượt ứng viên trong bảy đợt. Mười một lượt bị loại, gồm hai lượt được kéo dài. Năm lượt dừng khi chuyển về Huber theo lịch, năm lượt chưa đủ dữ liệu cuối năm. Không có lần thay Champion bằng Challenger. Cả 1.022 tổng có điểm trùng với cách một Challenger có hai đối chứng. Việc mở rộng danh sách không giải thích mức giảm MAE tuần từ 77,04 xuống 71,74 túi.

[Kiểm tra riêng đợt tháng 8](../reports/thesis_study/exploratory/horizons/august_shortlist.csv) huấn luyện lại toàn bộ 14 cấu hình đủ điều kiện tại đúng mốc 17/08 và chấm riêng trên cùng 36 rồi 57 kỳ. Thử nghiệm này chỉ chạy sau khi chốt dự báo. Hạng 6 không nằm trong nhóm năm, đạt MAE 32,50 sau 36 kỳ nhưng tăng lên 48,60 sau 57 kỳ. Hạng 11 có MAE thấp nhất sau 57 kỳ (47,72), chỉ thấp hơn Huber theo lịch 0,26 túi, chưa đạt mức giảm trên 1%.

[Lần so sánh tháng 11](../reports/thesis_study/exploratory/horizons/november_shadow.csv) ghi 28 tổng tuần bắt đầu từ 21/10 đến 17/11. Cột `challenger` lấy từ `shadow_total` đã ghi trong kho phát lại một đối chứng, các cột còn lại ghép theo ngày đầu kỳ. Cả hai cây dự báo thiếu ở cả 28 mốc, MAE lần lượt là 73,46 và 72,57 túi. Huber theo lịch đạt 53,11 túi.

[Thử độ dài lịch sử](../reports/thesis_study/exploratory/horizons/windows.csv) giữ nguyên Huber, bộ đặc trưng gần đây, lịch huấn luyện lại 90 ngày và 352 kỳ dự báo tuần. Độ dài cửa sổ tính theo ngày lịch. Giữ toàn bộ lịch sử cho MAE 70,28 túi. Các cửa sổ 90, 180, 337 và 365 ngày lần lượt cho 74,57, 72,32, 70,57 và 71,24 túi.

[Bảy cách chọn tuần](../reports/thesis_study/exploratory/horizons/weekly.csv) tách các mốc theo thứ bắt đầu (0 là thứ Hai, 6 là Chủ nhật). Trong mỗi dòng, các tuần không chồng lấn. Không cộng bảy dòng như bảy thử nghiệm độc lập.

[Từng dự báo](../reports/thesis_study/exploratory/horizons/scores.csv) ghi ngày bắt đầu kỳ. [So sánh theo cặp](../reports/thesis_study/exploratory/horizons/paired.csv) lấy MAE của mốc so trừ MAE tự chọn. Khoảng 95% dùng 10.000 lần lấy mẫu lại theo khối liên tiếp dài 14, 14 và 30 ngày, hạt giống 42, không bắc qua ngày thiếu. Đây là kết quả thăm dò trên năm đã xem. Độ phủ chỉ tính khi có khoảng. Riêng tầm một ngày, cách hiện hành có khoảng từ ngày đầu, còn các cách trực tiếp cần tích lũy 60 sai số.

[Thời gian](../reports/thesis_study/exploratory/horizons/runtime.csv) đo riêng phần tính toán trong bộ nhớ, một lần chạy cho mỗi mức 1 và 3 luồng. Trong `timing.csv`, cộng `design` và `issue` theo từng đêm rồi lấy trung vị và phân vị 95% theo `mode`, nhân 1.000 để đổi sang ms. Cột `issue_s` là tổng hai phần trong năm và `search_s` là tổng thời gian tìm kiếm. Không cộng ba lần chi phí tạo đặc trưng khi chạy chung. Số đo phụ thuộc máy và tải đồng thời.
