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

Mục 6.13 của [khóa luận](../report/bao-cao.pdf) so sánh bốn cách lập kế hoạch trên cùng các kỳ đủ dữ liệu. Trên giao diện, chọn **Mô hình riêng cho 1, 7 và 30 ngày** để xem tổng trực tiếp, khoảng dự báo và Champion của từng tầm. Mở **Xem quyết định và dự báo từng ngày** để xem dữ liệu huấn luyện, Challenger và ba cấu hình dẫn đầu sau lần xét. Thẻ ngày mai và mô phỏng vận động hiến vẫn dùng dự báo hiện hành. Chế độ này chỉ áp dụng cho tổng tiểu cầu Zenodo, tắt mặc định và không chạy trong giao thức nghiên cứu đã khóa.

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
for f in summary.csv paired.csv events.json scores.csv; do
  cmp "$RUN/w3/$f" "$RUN/w1/$f"
  cmp "$RUN/w3/$f" "reports/thesis_study/exploratory/horizons/$f"
done
```

Với kho thử riêng, đặt `multi_horizon: true` ở cấp cao nhất của cấu hình vận hành công khai có `policy`. Không dùng chung kho này với bản đã khóa. Sau khi nhận và kiểm tra dữ liệu, `daily.run_day` gọi ba nhánh trong cùng giao dịch ghi dự báo. Chỉ luồng chính ghi kho. API và lịch sử phát lại đọc `outlook.adaptive.periods` theo khóa `1`, `7`, `30`. Nếu không đủ dữ liệu cho cách tính cùng thứ, không phát hành kế hoạch. Nếu một nhánh riêng bị lỗi, kế hoạch dùng tổng hiện hành cho tầm đó, ghi mã lỗi và giữ trạng thái cũ. Nhánh lỗi không được tính là một kỳ thử thành công.

**Xem hai lần đổi mô hình.** Chọn ngày 28/05/2019 để xem đề xuất từ tối trước cho cả 7 và 30 ngày. Ngày 01/07, chỉ nhánh 7 ngày đổi sang cây quyết định với nhóm đặc trưng xu hướng và 337 ngày lịch sử. Tới 24/11, nhánh này chuyển sang cây dùng đặc trưng theo thứ và toàn bộ lịch sử. Nhánh 30 ngày giữ Huber. Xem [bảng MAE](../reports/thesis_study/exploratory/horizons/summary.csv) và [lịch sử xếp hạng](../reports/thesis_study/exploratory/horizons/events.json).

### Cách hệ thống đề xuất

- **Dữ liệu.** Mỗi dòng ứng với ngày đầu kỳ. Nhãn bằng tổng thực tế của cả kỳ. Tại thời điểm huấn luyện, loại kỳ chưa kết thúc và kỳ có ngày thiếu. Chỉ dùng đặc trưng lịch và nhu cầu có trước khi dự báo. Mốc chuẩn là trung bình 90 ngày trước đó, cần ít nhất 75 quan sát, chặn dưới ở 1. Các độ trễ và trung bình được biểu diễn theo mức lệch tương đối so với mốc chuẩn, thay độ lệch thiếu bằng 0. Biến đích là tổng chia cho tích của mốc chuẩn và số ngày, rồi trừ 1.
- **Danh sách.** Ba bộ đặc trưng theo thứ, gần đây và xu hướng kết hợp với Huber (SGD), Ridge, cây quyết định và lịch sử toàn bộ hoặc 337 ngày. Huấn luyện lại Champion là một trong 18 cấu hình. Riêng Champion Huber có thêm Fine-tuning 5 vòng trên nhãn mới từ trọng số đang dùng. Huấn luyện mới Huber dùng 30 vòng. Đây là danh sách giới hạn trong mã nguồn. Thêm họ mô hình cần triển khai cả huấn luyện lẫn suy luận và kiểm thử trước khi thêm vào danh sách.
- **Kích hoạt.** Sau 90 ngày hoặc sau ít nhất 56 ngày nếu MAE 28 kỳ tăng trên 25% so với 28 kỳ trước của cùng phiên bản. Khi có họ mô hình mới, nhánh xét lại danh sách. Khi sai số tăng, hệ thống ghi cả thống kê KS và độ nhạy theo đặc trưng bằng cách thay từng cột với dữ liệu lùi 52 tuần. Tín hiệu này giúp chẩn đoán, không tự quyết định thay mô hình.
- **Tìm và kiểm tra.** Sau khi công bố, cùng tiến trình xếp hạng trên ba khối 14 mốc, chỉ dùng dữ liệu có sẵn ở đầu mỗi khối để huấn luyện. Mỗi lần chỉ chọn tối đa một Challenger, cần giảm MAE trên 1% so với Champion hiện tại. Chạy song song từ đêm sau. Để thay Champion cần vượt lại 1% trên 28 kỳ mới cho tầm 1 và 7 ngày, 60 kỳ cho tầm 30 ngày. Hòa thì giữ Champion. Nếu thiếu dữ liệu thì bỏ qua lượt xét. Khi tạm dừng tự động, tiếp tục dự báo và ghi nhận sai số, không mở hoặc quyết định thử nghiệm. Tìm kiếm thất bại không thu hồi dự báo đã ghi.
- **Đối chiếu.** So sánh mô hình bằng tổng trực tiếp đã làm tròn. Khi tổng dài hạn nhỏ hơn tổng ngắn hạn, tăng tổng dài lên bằng tổng ngắn. Phân bổ chênh lệch cho ngày 2–7 và 8–30 theo tỷ trọng dự báo cùng thứ, dùng tỷ trọng đều nếu toàn bộ bằng 0. Ước lượng khoảng 80% từ sai số của tổng đã phát hành, tối thiểu 60 kỳ hoàn tất trong 365 ngày. Các vị trí trong biểu đồ ngày sau ngày đầu là lượng phân bổ.
- **Lưu vết.** Phiên bản, tham số dạng số, trạng thái chạy song song, sai số và Champion liền trước nằm trong `state.horizons` của kho vận hành. Đây là trạng thái riêng của thử nghiệm, chưa có alias MLflow riêng. Kết quả tìm kiếm xuất hiện trong kế hoạch tiếp theo. Có thể gọi `bloodcast.ops.horizons.rollback(store, 7, operator=..., reason=...)` trên kho thử để khôi phục riêng Champion tuần và hủy Challenger của tuần. Không sửa dự báo đã công bố.

### Đọc kết quả

[Từng dự báo](../reports/thesis_study/exploratory/horizons/scores.csv) ghi ngày bắt đầu kỳ. [So sánh theo cặp](../reports/thesis_study/exploratory/horizons/paired.csv) lấy MAE của mốc so trừ MAE tự chọn. Khoảng 95% dùng 10.000 lần lấy mẫu lại theo khối liên tiếp dài 14, 14 và 30 ngày, hạt giống 42, không bắc qua ngày thiếu. Đây là kết quả thăm dò trên năm đã xem. Độ phủ chỉ tính khi có khoảng. Riêng tầm một ngày, cách hiện hành có khoảng từ ngày đầu, còn ba cách trực tiếp cần tích lũy 60 sai số.

[Thời gian](../reports/thesis_study/exploratory/horizons/runtime.csv) đo riêng phần tính toán trong bộ nhớ, một lần chạy cho mỗi mức 1 và 3 luồng. Trong `timing.csv`, cộng `design` và `issue` theo từng đêm rồi lấy trung vị và phân vị 95% theo `mode`, nhân 1.000 để đổi sang ms. Cột `issue_s` là tổng hai phần trong năm và `search_s` là tổng thời gian tìm kiếm. Không cộng ba lần chi phí tạo đặc trưng khi chạy chung. Số đo phụ thuộc máy và tải đồng thời.
