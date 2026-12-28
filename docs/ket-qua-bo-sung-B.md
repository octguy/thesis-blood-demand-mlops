# Độ nhạy với ngày bắt đầu và so sánh với năm mốc dự báo mới

**Trên cùng 364 ngày năm 2019, chưa đủ bằng chứng cho thấy bắt đầu vào tháng 1/2018 có lợi hay bất lợi cho C so với trung bình mười một tháng còn lại.** Ở cả 12 lịch, điểm phạt của C cao hơn B. Khi bắt đầu lại vào đầu năm 2019, C có điểm thấp hơn Chronos-Bolt Tiny, nhưng chênh lệch chưa rõ sau hiệu chỉnh Holm. Trong các đối chiếu mô tả, Small và Base đều có điểm cao hơn C năm 2018 và thấp hơn C năm 2019. Cả bốn khoảng 95% đều chứa 0.

## 1. Cách đọc kết quả

Chỉ dùng nhu cầu tiểu cầu thật của [Zenodo 14651033](https://doi.org/10.5281/zenodo.14651033). Năm 2017 đã được dùng để chọn biến và thông số, năm 2018 để chọn mô hình và quy tắc, năm 2019 đã được xem. Không đổi thiết lập hay khuyến nghị đang dùng. [Giao thức](giao-thuc-bo-sung-B.md) khóa tại `89bd1b04134f420d004d48c82ac248dd0298a04e`. Thay đổi phạm vi tại `fd96ec79ed6c000a87ce988d5c56bc6106227431`.

Trước khi chạy, nhóm phát lại A, S1, S2, B và C trên tổng nhu cầu từng năm 2018 và 2019. Cả 10 lượt đều khớp mô hình và ngày của nghiên cứu gốc. Sai lệch tuyệt đối lớn nhất của các phân vị trước và sau chỉnh khoảng là **2,84 × 10⁻¹⁴ túi**, dưới giới hạn 10⁻⁸. Có 365 dự báo mỗi năm. Ngày 01/03/2019 thiếu số thật, chỉ điền bằng số tuần trước để tạo lịch sử. Loại ngày này khỏi nhãn học, các sai số chỉnh khoảng, đếm và chấm điểm.

Đây là bản phát lại thống kê như [T3 và T4](ket-qua-kiem-tra-do-ben.md), giả định xác nhận ngay các số thật cần kiểm tra và không áp dụng cổng chặn lần huấn luyện lại. A học một lần. S1 thêm kiểm tra dữ liệu. S2 thêm chỉnh khoảng. B học lại mỗi 90 ngày lịch. C còn so bảy mô hình khi có ít nhất 7 trong 28 ngày vượt cận trên, rồi chạy thử song song 28 ngày trước khi đổi. Khởi đầu bằng hồi quy phân vị. Mỗi lượt có 112 ngày khởi động, tách lịch học khỏi đoạn vận hành.

**Pinball** là trung bình điểm phạt ở ba phân vị 0,1, 0,5 và 0,9 người dùng thấy, tính bằng túi. Điểm thấp hơn tốt hơn. **Chênh lệch** bằng điểm của mốc trừ điểm của cách xét trên cùng ngày, nên dương có lợi cho cách xét. MAE là sai số tuyệt đối trung bình của trung vị. Độ phủ là tỷ lệ ngày nằm trong khoảng dự báo 80%.

**Hai phép chính ★, cùng chấm năm 2019**

| Phép so | Chênh lệch | Khoảng 95%, khối 14 ngày | p hai phía | p Holm | p khối vòng |
| --- | ---: | ---: | ---: | ---: | ---: |
| G5. C tháng 2–12 trung bình so với C tháng 1, bắt đầu năm 2018 | +0,00011 | [−0,0162 đến 0,0211] | 0,991 | 0,991 | 0,991 |
| G6. C so với Chronos-Bolt Tiny, bắt đầu năm 2019 | +0,05173 | [−0,0755 đến 0,2016] | 0,460 | 0,921 | 0,470 |

Lấy mẫu lại theo cặp trong từng năm bằng khối liền, hạt giống 42. Khối 14 ngày không bắc qua ngày thiếu. Với phép ★, dùng 50.000 lần và p hai phía quy tâm, hiệu chỉnh Holm chung cho hai phép ở mức 5%. Khối 7 và 28 ngày đều cho khoảng chứa 0 ở cả hai phép. p khối vòng chỉ để đối chiếu. Các phép còn lại dùng 10.000 lần, chỉ mô tả. Khoảng theo ngày phụ thuộc các lần đổi mô hình đã xảy ra và có thể quá hẹp khi số lần đổi ít. Chưa đủ bằng chứng không có nghĩa là hai cách tương đương.

*Tệp* [agreement.csv](../reports/thesis_study/gaps/B/agreement.csv), [primary.csv](../reports/thesis_study/gaps/B/primary.csv).

## 2. G5. Ngày bắt đầu có làm thay đổi nhận xét về C?

**Cách làm.** Lấy ngày đầu từng tháng năm 2018 làm ngày đích đầu tiên, học từ toàn bộ lịch sử có trước đó. Chạy liên tục đến 31/12/2019, giữ lịch học, lịch sử sai số và quyết định chọn mô hình khi chuyển năm. Chỉ chấm các ngày có số thật năm 2019 để mọi lịch gặp đúng cùng nhu cầu. Phép ★ lấy trung bình **điểm từng ngày** của C qua 11 lịch từ tháng 2 đến tháng 12 rồi so với tháng 1.

**Bảng G5. Pinball năm 2019 và số lần đổi mô hình trong năm**

| Tháng bắt đầu năm 2018 | A và S1 | S2 | B | C | C so với B | Số lần C đổi |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 4,825 | 4,764 | 4,760 | 4,811 | −0,051 | 2 |
| 02 | 4,832 | 4,766 | 4,767 | 4,817 | −0,051 | 2 |
| 03 | 4,825 | 4,777 | 4,796 | 4,811 | −0,015 | 2 |
| 04 | 4,823 | 4,764 | 4,760 | 4,811 | −0,051 | 2 |
| 05 | 4,815 | 4,759 | 4,768 | 4,777 | −0,008 | 2 |
| 06 | 4,811 | 4,762 | 4,795 | 4,812 | −0,018 | 2 |
| 07 | 4,808 | 4,763 | 4,760 | 4,812 | −0,052 | 2 |
| 08 | 4,808 | 4,759 | 4,769 | 4,814 | −0,045 | 2 |
| 09 | 4,805 | 4,760 | 4,791 | 4,812 | −0,021 | 2 |
| 10 | 4,801 | 4,754 | 4,755 | 4,810 | −0,055 | 2 |
| 11 | 4,794 | 4,753 | 4,770 | 4,813 | −0,043 | 2 |
| 12 | 4,800 | 4,757 | 4,787 | 4,830 | −0,043 | 3 |

Chênh lệch được tính trước khi làm tròn. Không lịch nào đổi mô hình trước năm 2019. Độ chênh giữa pinball cao nhất và thấp nhất là 0,038 ở A và S1, 0,025 ở S2, 0,041 ở B và 0,054 ở C. C đạt 4,7766 khi bắt đầu tháng 5 và 4,8303 khi bắt đầu tháng 12. Trung bình 11 lịch là 4,81077 so với 4,81088 của tháng 1. Hai lịch tháng 1 và tháng 4 cách nhau đúng một chu kỳ 90 ngày, có điểm C trùng từng ngày chấm.

**Câu có thể dùng.** Trên cùng các ngày năm 2019, C có điểm phạt cao hơn B từ 0,008 đến 0,055 túi ở cả 12 lịch. Khoảng 95% của từng chênh lệch C với B đều chứa 0. Chưa thấy lợi thế rõ khi khởi động vào tháng 1 so với trung bình các tháng còn lại.

**Giới hạn.** Mười hai lịch chồng lấn, cùng gặp một năm nhu cầu. Không thể tính chúng như 12 lần lặp độc lập. Đổi ngày bắt đầu cũng thay đổi lượng dữ liệu học ban đầu, tuổi mô hình và thời điểm học lại. Phép ★ đo hướng trung bình nên có thể che khuất các thay đổi trái chiều.

*Tệp* [scores.csv](../reports/thesis_study/gaps/B/scores.csv) và [descriptive.csv](../reports/thesis_study/gaps/B/descriptive.csv), các dòng G5. Hậu tố `_Jan` chỉ lịch tháng 1 của cùng chính sách.

## 3. G6. B và C so với dự báo cùng thứ, ETS và mô hình học sẵn

**Cách làm.** [Nghiên cứu trước](giao-thuc-2019-v2.md) đã dùng trung bình bảy ngày và ARIMA. T3 đã xét trung bình đều bảy mô hình. Ở đây chấm thêm năm mốc, chạy riêng từ 01/01 mỗi năm như nghiên cứu gốc. Vì vậy, điểm C năm 2019 ở đây khác G5, nơi lịch học và các quyết định được giữ từ 2018.

Cả năm mốc chỉ nhận lịch sử nhu cầu từ 01/01/2016 đến hết ngày trước ngày đích, không nhận thời tiết hay lịch nghỉ lễ. B và C giữ bộ biến đã chọn. Với mọi mốc, nhóm sắp phân vị, chặn dưới tại 0 và **chỉnh khoảng bằng đúng 56 sai số gần nhất như B và C**, không đổi trung vị. Phép so xét toàn bộ cách dự báo, không tách riêng tác động của biến đầu vào.

- **Cùng thứ** lấy trung bình bốn tuần gần nhất. Hai cận lấy thêm phân vị sai số có dấu của các dự báo trước đó.
- **ETS** dùng san bằng mũ với sai số cộng, không xu thế, mùa cộng bảy ngày. Ước lượng mỗi 90 ngày, giữ cả phương sai giữa hai lần học. Bộ lọc cập nhật từng ngày, bỏ qua quan sát bị thiếu. Cả hai năm đều không gặp lần tối ưu không hội tụ.
- **Chronos-Bolt** dùng các bản [Tiny](https://huggingface.co/amazon/chronos-bolt-tiny/tree/b2a474ce261ca45f27a2113e01fc731cf34f9095), [Small](https://huggingface.co/amazon/chronos-bolt-small/tree/a910a04544e1ca518777f0ebc30f0ca2a0ea08bb) và [Base](https://huggingface.co/amazon/chronos-bolt-base/tree/64e60f42d25e2774fb7b95e1f6ea8d9999d6dcd3) để dự báo trực tiếp ba phân vị, không học thêm. Toàn bộ lịch sử tại mỗi lần phát nằm trong giới hạn 2.048 ngày. Trong năm mốc, chỉ ETS bỏ qua quan sát ngày khuyết thay vì dùng số điền.

**Phần bổ sung sau khi xem kết quả Tiny.** Nhóm khóa thêm Small và Base tại `fb56645b14ebccbed4e7fccae606b9ac967652c5` trước khi chạy hai bản này. Cả ba bản dùng cùng quy tắc cắt lịch sử và chỉnh khoảng. Small hoàn tất trong khoảng 99 giây. Base chạm giới hạn 600 giây trên một luồng CPU ARM trước khi có tệp dự báo đầy đủ. Đây là giới hạn tài nguyên. Sau khi xem điểm Small và trước khi biết bất kỳ điểm nào của Base, nhóm [nâng giới hạn lên ba giờ](giao-thuc-bo-sung-B.md#thay-đổi) tại `5118f8688940ba99f4b5de9fafb86f0a6a91c0a5` để tránh bỏ sót kết quả có thể có lợi cho mô hình lớn. Lần chạy lại trên CPU hai luồng hoàn tất 842 ngày trong khoảng 13 phút, kể cả bước kiểm tra Tiny. Ở cả ba phân vị gốc của Tiny trên 842 ngày, sai lệch tuyệt đối lớn nhất là 0,0000073 túi, dưới giới hạn 0,001. Tám đối chiếu với Small và Base chỉ để mô tả, không thay đổi hai phép ★ hay hiệu chỉnh Holm. Trong các tệp CSV, `Chronos` là Tiny, `Chronos-Small` và `Chronos-Base` là hai bản bổ sung.

**Bảng G6a. Điểm sau chỉnh khoảng**

| Năm | Cách | Pinball | MAE | Độ phủ | Độ rộng |
| --- | --- | ---: | ---: | ---: | ---: |
| 2018 | B và C | 3,918 | 12,15 | 80,3% | 38,42 |
| 2018 | Cùng thứ | 4,896 | 15,13 | 78,9% | 47,24 |
| 2018 | ETS | 4,083 | 12,63 | 80,8% | 39,64 |
| 2018 | Tiny | 3,963 | 12,29 | 80,8% | 38,17 |
| 2018 | Small | 3,962 | 12,34 | 80,3% | 37,86 |
| 2018 | Base | 3,936 | 12,30 | 80,5% | 38,34 |
| 2019 | B | 4,760 | 14,39 | 80,8% | 46,02 |
| 2019 | C | 4,772 | 14,37 | 79,7% | 45,24 |
| 2019 | Cùng thứ | 5,862 | 17,87 | 78,0% | 55,96 |
| 2019 | ETS | 5,026 | 14,96 | 79,7% | 46,49 |
| 2019 | Tiny | 4,824 | 14,58 | 79,7% | 46,40 |
| 2019 | Small | 4,734 | 14,29 | 79,1% | 46,27 |
| 2019 | Base | 4,696 | 14,27 | 78,6% | 45,10 |

**Bảng G6b. Chênh lệch pinball và khoảng 95% với khối 14 ngày**

| So với | B và C năm 2018 | B năm 2019 | C năm 2019 |
| --- | ---: | ---: | ---: |
| Cùng thứ | 0,978 [0,562 đến 1,480] | 1,101 [0,641 đến 1,440] | 1,090 [0,620 đến 1,431] |
| ETS | 0,165 [0,019 đến 0,302] | 0,266 [0,092 đến 0,499] | 0,254 [0,104 đến 0,464] |
| Tiny | 0,045 [−0,023 đến 0,118] | 0,063 [−0,061 đến 0,199] | ★ 0,052 [−0,076 đến 0,202] |
| Small | 0,044 [−0,025 đến 0,127] | −0,026 [−0,166 đến 0,115] | −0,037 [−0,202 đến 0,125] |
| Base | 0,018 [−0,045 đến 0,091] | −0,064 [−0,203 đến 0,072] | −0,075 [−0,232 đến 0,073] |

C không đổi mô hình năm 2018 và đổi hai lần năm 2019. Năm 2019, ETS, C và Tiny cùng đạt độ phủ 79,7%. Độ rộng trung bình của khoảng dự báo ở C nhỏ hơn ở hai mốc này. Độ phủ chung không cho biết mức sai từng phía hay từng ngày.

**Câu có thể dùng.** Trong các đối chiếu mô tả, B và C có điểm phạt thấp hơn trung bình cùng thứ và ETS ở cả hai năm. So với Chronos-Bolt Tiny, mức giảm của C năm 2019 là 0,052 túi, chưa đủ bằng chứng về lợi ích sau hiệu chỉnh Holm. Năm 2018, điểm của Small và Base lần lượt cao hơn C 0,044 và 0,018 túi. Năm 2019, hai bản này lần lượt thấp hơn C 0,037 và 0,075 túi. Base có điểm thấp nhất trong bảng năm 2019, nhưng độ phủ chỉ đạt 78,6% so với 79,7% của C. Với khối 7, 14 và 28 ngày, mọi khoảng 95% khi so Small hoặc Base với B và C đều chứa 0. Chưa thể kết luận mô hình lớn hơn dự báo tốt hơn.

**Giới hạn về tập học trước.** Cả ba bộ trọng số có mã SHA-256 trùng với bản công bố ngày 13/11/2024 của từng mô hình ([Tiny](https://huggingface.co/api/models/amazon/chronos-bolt-tiny/tree/6904c2c38d12fb281d38cbf589c9171bfc050066), [Small](https://huggingface.co/api/models/amazon/chronos-bolt-small/tree/0e96a1377adca89eebae3bbde4f859dc3b9f4b46), [Base](https://huggingface.co/api/models/amazon/chronos-bolt-base/tree/083dedcc4658bae426028d1bb6cbb940bcde10b9)). [Bản ghi Zenodo](https://zenodo.org/records/14651033) được công bố ngày 15/01/2025, sau mốc này. Do đó trọng số không thể học từ lần công bố đó. [Mô tả của tác giả](https://huggingface.co/amazon/chronos-bolt-tiny) không cho phép loại trừ một bản khác của cùng chuỗi đã có trước đó.

*Tệp* [baselines.csv](../reports/thesis_study/gaps/B/baselines.csv), [scores.csv](../reports/thesis_study/gaps/B/scores.csv), [primary.csv](../reports/thesis_study/gaps/B/primary.csv), [descriptive.csv](../reports/thesis_study/gaps/B/descriptive.csv), các dòng tương ứng G6.

## 4. Chạy lại

Dùng Python 3.12 và thư viện trong `requirements.lock.txt` như [hướng dẫn tái lập](tai-lap.md), với mã của vòng này. Đặt `SOURCE` trỏ đến tệp CSV Zenodo gốc, `WORK` đến thư mục làm việc ngoài kho mã và `REFS` đến thư mục có `R2018_paid/daily_scores.csv` và `R2019/P/daily_scores.csv` của nghiên cứu gốc. Kiểm tra mã băm trong `agreement.csv`. Chạy ở thư mục gốc. Chỉ bước tạo dự báo Chronos dùng môi trường riêng.

```bash
set -e
python tools/run_gaps_b.py --source "$SOURCE" --work "$WORK" --references "$REFS" --workers 5 --verify-only
python -m venv "$WORK/env"
"$WORK/env/bin/pip" install chronos-forecasting==2.2.2 torch==2.9.1 transformers==4.57.3 pandas==3.1.2 numpy==2.4.6
for size in tiny small; do
  "$WORK/env/bin/python" tools/gaps_b_bolt.py --source "$SOURCE" --work "$WORK" --size "$size"
done
nice -n 15 timeout 10800 "$WORK/env/bin/python" tools/gaps_b_bolt.py --source "$SOURCE" --work "$WORK" --size base --device cpu
python tools/run_gaps_b.py --source "$SOURCE" --work "$WORK" --references "$REFS" --workers 5
```

Lệnh chạy Base tự đối chiếu Tiny trước và dừng nếu vượt ngưỡng. Mỗi lô hoàn tất được lưu riêng theo phiên bản trọng số và thiết bị. Khi bị ngắt, chạy lại cùng lệnh để tiếp tục từ lô còn thiếu. Chương trình tải cấu hình và trọng số từ kho công khai của Amazon trên Hugging Face, kiểm tra SHA-256 trước khi dùng. Cả ba bản dùng lô 16 chuỗi với số thực 32 bit. Đổi thiết bị hay kích thước lô có thể làm khác chữ số cuối. Chương trình chính có thể dùng lại dự báo đã lưu theo từng mô hình. Mỗi lần chạy đều đối chiếu với nghiên cứu gốc trước khi chấm G5 và G6. Nhóm đã kiểm tra độc lập 70 dòng điểm, 80 phép so ban đầu và hai giá trị p đã hiệu chỉnh từ các phân vị đã phục vụ. Khi bổ sung Base, nhóm dùng lại dự báo từng ngày đã lưu, đối chiếu B và C với tệp gốc và tính lại các khoảng. Các điểm và chênh lệch đã công bố giữ nguyên. Nhóm kiểm tra độc lập Small và Base từ ba phân vị gốc, kể cả chỉnh khoảng theo từng ngày. Bốn dòng điểm và tám chênh lệch với cả ba độ dài khối đều khớp. Các bảng tổng hợp nằm trong [thư mục kết quả](../reports/thesis_study/gaps/B/). Dự báo từng ngày ở `$WORK/daily.csv.gz`, trọng số và bộ nhớ đệm đều nằm ngoài kho mã.
