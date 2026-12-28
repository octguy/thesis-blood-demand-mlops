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
