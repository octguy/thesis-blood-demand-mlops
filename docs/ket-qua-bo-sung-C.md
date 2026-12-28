# Kiểm tra bổ sung C — nhận tệp và giới hạn thời gian của dự báo

Nhóm khóa [giao thức có G8 và G9](giao-thuc-bo-sung-C.md) ở `b08fb3955ec5fd00f78a2769d6a8fd465a67e76d` sau một lượt rà soát độc lập. Nguồn duy nhất là nhu cầu tiểu cầu Zenodo 14651033. Năm 2018 đã dùng để chọn thiết lập, năm 2019 đã được xem. Không đổi mô hình, ngưỡng hay khuyến nghị.

**Đối chứng trên dữ liệu thật.** Trước khi thử, nhóm dựng lại dự báo cuốn chiếu và phát lại A, S1, S2, B, C. Mỗi cách có 365 dự báo mỗi năm. Cả 3.650 lượt đều khớp mô hình và nằm trong biên $10^{-8}$ túi so với kết quả đã lưu. Sai lệch tuyệt đối lớn nhất là $2{,}84 \times 10^{-14}$ túi. Ngày 01/03/2019 có dự báo nhưng thiếu số thật, nên không dùng để học, chỉnh khoảng hay chấm điểm.

G8 và G9 kiểm tra từng trường hợp đã chọn, không ước lượng tỷ lệ lỗi ngoài thực tế. Không còn phép so chính giữa hai mức trung bình sau khi thu hẹp phạm vi, nên không lấy mẫu lại và không có p cần hiệu chỉnh Holm.

## G8. Hệ thống có nhận ra tệp sai?

**Cách làm.** Bên cạnh bản sạch, nhóm tạo 20 biến thể giả lập từ 902 dòng đến hết 20/06/2018. Với từng tệp giả lập, nhóm gọi các hàm nhận dữ liệu thật của đêm 21/06, từ kiểm tra ngày muộn nhất đến đọc lại phần được nhận, kiểm định, dựng biến và kiểm tra trước dự báo. Với mỗi tệp được nhận, nhóm so theo ngày cả hai thành phần, tổng, hai nhiệt độ và chỉ báo mưa với các cột gốc. Một thông báo được coi là rõ về kỹ thuật khi chỉ ra cột, dòng, ngày, mã hóa hoặc giá trị gây lỗi. Cách chấm này không đánh giá người dùng có hiểu thông báo hay không.

**Bảng G8. Kết quả trên 20 tệp giả lập và một đối chứng thật**

| Tệp | Số tệp | Kết quả |
| --- | ---: | --- |
| Đối chứng thật | 1 | Đọc đúng |
| Giả lập đảo thứ tự cả cột hoặc bỏ dấu BOM của UTF-8 | 2 | Đọc đúng |
| Giả lập đổi tên D2, bỏ D1, bỏ MaxTemp | 3 | Dừng, nêu cột thiếu |
| Giả lập UTF-16 hoặc byte không hợp lệ | 2 | Dừng, nêu lỗi giải mã |
| Giả lập thay cột lịch bằng ngày ISO hoặc ngày/tháng/năm | 2 | Dừng, nêu thiếu cột thứ |
| Giả lập sai thứ, tháng, năm hoặc lặp dòng cuối | 4 | Dừng, nêu dòng hoặc ngày không hợp lệ |
| Giả lập thiếu 05/06 hoặc cắt cả dòng cuối | 2 | Dừng, hỏi đúng ngày |
| Giả lập chữ trong D1 hoặc nhiệt độ | 2 | Dừng, nêu giá trị không đổi được sang số |
| Giả lập bỏ 05–11/06 | 1 | Dừng nhưng hỏi sai tuần |
| Giả lập mất chữ số cuối của D2 | 1 | Nhận sai tổng một ngày, lệch 54 túi |
| Giả lập hoán đổi hai nhãn D1 và D2 | 1 | Nhận sai thành phần cả 902 ngày, tổng vẫn đúng |

**Ba giới hạn thấy được trên tệp giả lập.** Với tệp giả lập thiếu trọn một tuần, chương trình báo thiếu 14–20/06 thay vì 05–11/06. Zenodo không có cột ngày trực tiếp. Khi mất đúng bảy ngày trong cùng tháng, thứ vẫn khớp và chương trình gán những dòng sau vào tuần trước. Theo tiêu chí ban đầu, 16 tệp giả lập bị từ chối kèm chi tiết. Nếu yêu cầu chỉ đúng ngày thiếu, còn 15 tệp giả lập đạt, một tệp dừng nhưng chẩn đoán sai.

Hai tệp giả lập lọt qua đều có số đọc được và nhãn cột hợp lệ. Trong tệp giả lập bị cắt một chữ số, D2 bị đọc thành 6 thay vì 60, vẫn là số hợp lệ. Trong tệp giả lập hoán đổi nhãn, tổng D1 + D2 không đổi nên kiểm tra tổng không thể nhận ra. Chỉ đảo thứ tự cả cột cùng nhãn trong tệp giả lập vẫn cho kết quả đúng.

**Câu có thể dùng.** Trong 20 tệp biến đổi giả lập, hệ thống đọc đúng 2 tệp và chặn 16 tệp, trong đó có 1 tệp bị báo sai tuần. Hai tệp giả lập còn lại được nhận với số sai, một trường hợp làm sai tổng nhu cầu.

**Giới hạn.** G8 chỉ xét bộ đọc Zenodo, với nhật ký nhập trống và một ngày nhận cố định. Phép thử giả lập dừng ở bước kiểm tra đầu vào, không đo tác động sau khi một người xác nhận hay sau khi đối chiếu với kho cũ. Không thể từ các tệp giả lập này suy ra tỷ lệ sai trong vận hành.

*Tệp kết quả* [G8_files.csv](../reports/thesis_study/gaps/C/G8_files.csv). Ba trường hợp được tái hiện bằng dữ liệu giả lập trong [test_gaps_c.py](../tests/test_gaps_c.py). Không sửa mã vận hành.

## G9. Dự báo ngày T có phụ thuộc số liệu từ ngày T trở đi?

**Cách làm.** Mỗi lần giả lập bắt đầu lại từ tệp gốc. Từ T đến hết năm, nhóm cộng 11 vào D1, 17 vào D2, 3 vào cả hai nhiệt độ và đảo chỉ báo mưa. Nhóm đọc lại từng tệp giả lập để kiểm tra mọi giá trị cần đổi thực sự đã đổi, còn phần trước T giữ nguyên. Lịch và vị trí ngày thiếu không đổi. Vì 01/03/2019 không có dòng, hai phép giả lập từ 01/03 và 02/03 đổi cùng một đoạn dữ liệu nhưng kiểm tra hai dự báo khác nhau.

Ở bước phát lại, hai nhánh sạch và giả lập đều dựng biến từ tệp cả năm, học lại theo lịch và so đến hết T. Nhóm so cả dòng học thực của các lượt học đến T, kiểm tra ngày học cuối đứng trước ngày bắt đầu dự báo và loại ngày điền. Khi so biến, nhóm bỏ nhãn nhu cầu và giữ mọi cột dự báo, kể cả thời tiết trễ. Khi so chính sách, nhóm kiểm tra cả ba phân vị gốc và ba phân vị người dùng thấy, mô hình được chọn, số lần vượt cận, cảnh báo và lịch sử quyết định.

**Bảng G9a. Đối chiếu với tương lai giả lập tại 17 ngày T**

| Phần kiểm tra | Số cặp khớp | Sai lệch lớn nhất |
| --- | ---: | ---: |
| Dòng học và biến, gồm thời tiết, của bản giả lập | 17/17 | 0 |
| Bảy mô hình giả lập học lại mỗi 90 ngày | 119/119 | 0 túi |
| Hồi quy phân vị giả lập giữ nguyên sau lần học đầu năm | 17/17 | 0 túi |
| Năm cách vận hành, trước và sau chỉnh khoảng trong giả lập | 85/85 | 0 túi |
| Quyết định của năm cách trong giả lập | 85/85 | Không khác |

Mỗi cặp giả lập trong bảng là một ngày T với một mô hình hoặc một cách vận hành, xét đồng thời cả ba phân vị khi so dự báo. Bảy mô hình gồm Ridge, Lasso, ElasticNet, hồi quy phân vị, HistGradientBoosting, LightGBM và XGBoost. A và S1 giữ nguyên dự báo gốc, S2 thêm chỉnh khoảng, B thêm học lại theo lịch, C thêm so mô hình và chạy thử song song (shadow).

**Đường chạy hằng đêm của C.** Mỗi năm có hai kho SQLite và hai kho MLflow cục bộ độc lập, một bên nhận nguồn thật, bên kia nhận nguồn có phần tương lai giả lập. Tại mỗi T, nhóm đưa cả tệp vào `flows._load` ở chế độ phát lại. Hàm này chỉ chuyển cho đêm các dòng trước T. Nhóm chạy `flows.night` ở 17 mốc mỗi bên và dùng `daily.run_day` để nối lịch sử giữa các mốc. Nhóm lấy lại các tệp đã nhận từ bộ nhớ đệm DVC và so từng byte ở các đêm thử giả lập.

**Bảng G9b. Các mốc thử tương lai giả lập trên đường hằng đêm của C**

| Ngày T | Điều quan sát ở hai nhánh sạch và giả lập | Số cặp đêm khớp |
| --- | --- | ---: |
| 31/03, 01–02/04 cả hai năm | Học lại ngày 01/04 | 6/6 |
| 28/02, 01–02/03/2019 | Phát dự báo ngày khuyết, xác nhận thiếu vào đêm kế tiếp | 3/3 |
| 23/08, 21/11/2019 | Cảnh báo mở, so mô hình và bắt đầu shadow | 2/2 |
| 19–21/09/2019 | Chuyển từ hồi quy phân vị sang Lasso ngày 20/09 | 3/3 |
| 18–20/12/2019 | Chuyển từ Lasso sang Ridge ngày 19/12 | 3/3 |

Trong 17 cặp đêm giả lập, tệp nhận được, biến dự báo, thông tin chỉnh khoảng, cảnh báo, mô hình, dự báo của từng vai trò và loại sự kiện đều trùng. Bốn cặp đêm giả lập có cả dự báo shadow. Ở mốc giả lập 02/03/2019, mỗi nhánh dừng lần đầu vì thiếu ngày 01/03, rồi chạy lại thành công sau khi xác nhận “chưa biết”. Ở 17 đêm đối chứng sạch, sai lệch lớn nhất với dự báo C đã lưu là 0 túi.

**Câu có thể dùng.** Tại 17 ngày đã chọn, thay nhu cầu và thời tiết từ chính ngày dự báo trở đi bằng số liệu giả lập không làm thay đổi dự báo của bảy mô hình, năm cách vận hành hay đường chạy hằng đêm của C. Hai lần đổi mô hình trong phép thử giả lập vẫn xảy ra đúng ngày.

**Giới hạn.** Phép thử giả lập chỉ bao phủ các ngày và cách thay số đã nêu. Những ngày này được chọn có chủ đích sau khi biết lịch học và đổi mô hình. Các đoạn giả lập chồng lấn nhau. Bản phát lại giả lập dùng dự báo cuốn chiếu, không chạy kiểm tra nhận dữ liệu hay cổng chặn học lại. Hai bước này có chạy trong phép thử giả lập qua đường đêm của C. Nhóm chỉ chạy đường đêm của C với thiết lập nghiên cứu, hoãn đồng bộ kết quả lên MLflow và không thử bộ lập lịch, dịch vụ mạng hay đường nhập trực tiếp. Kết quả giả lập không loại trừ mọi dạng rò rỉ, đặc biệt việc chọn biến hoặc thông số sau khi biết kết quả một năm.

*Tệp kết quả* [agreement.csv](../reports/thesis_study/gaps/C/agreement.csv), [G9_replay_2018.csv](../reports/thesis_study/gaps/C/G9_replay_2018.csv), [G9_replay_2019.csv](../reports/thesis_study/gaps/C/G9_replay_2019.csv), [G9_nights.csv](../reports/thesis_study/gaps/C/G9_nights.csv). Các cột số mang tên mô hình hoặc chính sách ghi sai lệch tuyệt đối lớn nhất đến hết T. Hậu tố 90 là học theo lịch, 0 là cố định. Các cột `same_*` ghi kết quả so hai nhánh.

## Chạy lại

Dùng môi trường và tệp Zenodo đã đối chiếu mã băm theo [hướng dẫn tái lập](tai-lap.md), rồi chuyển về phiên bản chứa chương trình này. Đặt `daily_scores.csv` của hai nghiên cứu gốc dưới `REF/R2018/P/` và `REF/R2019/P/`. Dùng thư mục riêng ngoài kho mã cho `WORK`, không đặt biến môi trường trỏ sang kho vận hành hoặc MLflow khác.

```bash
python tools/run_gaps_c.py --references REF --work WORK
python -m pytest -q tests/test_gaps_c.py
python -m pytest -q tests/test_gaps_c.py --runxfail
```

Một lượt rà soát độc lập đã đối chiếu các bảng với bản ghi từng ngày, kho SQLite và tệp lưu trong DVC.

Lệnh đầu tạo năm bảng trong `WORK`, có thể chạy tiếp từ các ngày đã xong. Dùng thư mục mới khi đổi mã hay đầu vào. Nhóm chạy từng phần bằng `--stage verify`, `--stage G8`, `--stage G9`, bốn nhánh `--arm` theo năm và nguồn, rồi `--stage night`. Mỗi lần đều đối chiếu lại hai năm trước khi phân tích. Lệnh kiểm thử thứ nhất ghi hai phép đạt và ba lỗi đã biết (`xfail`). Lệnh cuối cố ý để cả ba phép thử giả lập này thất bại.
