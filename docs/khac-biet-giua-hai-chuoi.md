# Vì sao lợi ích của huấn luyện lại có thể khác giữa hai chuỗi?

**Trên tiểu cầu, một phần việc đã được làm mỗi tối dù mô hình giữ nguyên.** Khi nhu cầu gần đây tăng, trung bình 90 ngày tăng theo. Mô hình dự báo phần cao hơn hoặc thấp hơn trung bình ấy rồi cộng lại mức mới. Trên cùng 729 ngày, khi bỏ cách xử lý này, học lại giúp giảm pinball sau chỉnh khoảng trung bình 0,068 túi. Khi dùng đủ cả hai bước trừ và cộng mức nền, mức giảm là −0,008 túi và khoảng 95% chứa 0.

**Trên hồng cầu tại bệnh viện, huấn luyện lại định kỳ giảm rõ pinball ngay cả khi đã chỉnh khoảng. Tác động riêng lên độ phủ chưa rõ. Không có lần đổi mô hình nên chưa đánh giá được tác dụng của việc đổi.** Đây là phạm vi kết luận của [khóa luận, phần thảo luận](../report/bao-cao.tex) và [T10](ket-qua-kiem-tra-do-ben.md). Chưa có căn cứ công khai xác định vì sao. Một phép so rõ và một phép so chưa rõ cũng chưa chứng minh hai hiệu ứng khác nhau. Cần ước lượng trực tiếp hiệu của hai lợi ích theo cùng thiết kế và thang đo.

## Từ kết quả đã khóa đến câu hỏi mới

Gọi $G$ là pinball khi giữ nguyên mô hình trừ pinball khi học lại mỗi 90 ngày, tính theo cặp trên cùng ngày. $G>0$ có lợi cho học lại. Điểm phạt tính bằng túi, không phải số túi tiết kiệm được.

- [T5](giao-thuc-kiem-tra-do-ben.md) đã thay **cả đích học và biến đầu vào**. Trước chỉnh khoảng, $G$ khi dự báo thẳng trừ $G$ khi có mức nền bằng 0,100 túi, khoảng 95% [0,049 đến 0,161], $p$ sau Holm 0,00564. T5 chưa tách hai bước và chưa so trên khoảng đã chỉnh như T10.
- [T4 và T11](ket-qua-kiem-tra-do-ben.md) giới hạn cách giải thích. Chạy liên tục từ 2017, lợi ích của B so với giữ mô hình có chỉnh khoảng vẫn chưa rõ. Chỉ học 337 ngày gần nhất còn kém học toàn bộ lịch sử. Trong hai đợt tăng của 2019, sau 28 ngày mức nền còn dịch ngược chiều. Không thể giả định mức nền theo kịp mọi cú tăng.
- [G5](ket-qua-bo-sung-B.md) thay ngày bắt đầu của C, [G9](ket-qua-bo-sung-C.md) kiểm tra thông tin tương lai ở các mốc chọn trước, [G15](ket-qua-bo-sung-E.md) so thêm các họ mô hình. G15 gợi ý vai trò của cách đặt đích nhưng các mô hình đều học lại. Các phép này chưa tách lợi ích của học lại khi chỉ đổi một thành phần.

Các bảng tiếp theo là **phân tích thăm dò ngoài giao thức**, sau khi đã xem hai năm. Chỉ dùng nhu cầu tiểu cầu thật của Zenodo 14651033. Không thay đổi kết quả đã khóa hoặc khuyến nghị vận hành.

## Giữ nguyên dữ liệu, đổi một bước mỗi lần

Với $m_t$ là trung bình tối đa 90 ngày trước ngày $t$, dùng ít nhất 28 ngày, ta có hai lựa chọn độc lập. Mô hình học $y_t$ hoặc $y_t-m_t$ rồi cộng lại $m_t$ khi phát dự báo. Đầu vào là các giá trị trễ và trung bình 7 ngày ở dạng gốc hoặc cùng trừ $m_t$. Thứ, lịch nghỉ và thời tiết giữ nguyên theo bộ biến của từng mô hình.

**Lợi ích của học lại, trung bình hồi quy phân vị và LightGBM, 2018–2019**. Trong ngoặc vuông là khoảng 95% mô tả theo khối 14 ngày.

| Đích học | Đầu vào nhu cầu | Trước chỉnh | Sau chỉnh |
|---|---|---:|---:|
| Nhu cầu | Gốc (`direct`) | 0,092 [0,039 đến 0,152] | 0,068 [0,026 đến 0,116] |
| Nhu cầu | Trừ nền (`lags_only`) | 0,247 [0,176 đến 0,318] | 0,143 [0,100 đến 0,192] |
| Phần lệch | Gốc (`target_only`) | 0,029 [−0,019 đến 0,067] | 0,018 [−0,023 đến 0,054] |
| Phần lệch | Trừ nền (`level`) | −0,007 [−0,026 đến 0,005] | −0,008 [−0,028 đến 0,006] |

**Khi giữ đầu vào đã trừ nền**, đổi từ học nhu cầu sang học phần lệch làm lợi ích học lại sau chỉnh giảm 0,151 [0,107 đến 0,208]. Nếu chỉ trừ nền ở đầu vào, mô hình mất thông tin về mức tuyệt đối trong các biến đó nhưng vẫn phải đoán cả tổng. Học lại có thể bù một phần. Điểm cố định sau chỉnh của ô này là 5,450, nên mức cải thiện lớn không có nghĩa đây là cách dự báo tốt hơn.

**Khi giữ đầu vào gốc**, đổi đích làm lợi ích giảm 0,050 [−0,009 đến 0,119]. Các giá trị trễ gốc đã mang thông tin về mức. Không thể gán một tác dụng cố định cho riêng việc đổi đích. Hiệu của hai mức giảm này là 0,100 [0,040 đến 0,166] túi sau chỉnh (dòng `interaction`), khác phép so đường chéo của T5.

**So hai cách của T5 sau chỉnh**, chênh lệch còn 0,076 [0,035 đến 0,129]. Khối 7 và 28 ngày lần lượt cho [0,037 đến 0,119] và [0,031 đến 0,141]. Với đủ mức nền, $G$ sau chỉnh ở hồi quy phân vị và LightGBM lần lượt là 0,013 và 0,009 năm 2018, −0,018 và −0,034 năm 2019. Hai năm đổi dấu. Chưa thể kết luận học lại vô ích hoặc hai cách tương đương.

## Học lại đã thay đổi dự báo ở đâu?

Tại mỗi lần học lại, cả bản cũ và bản mới cùng dự báo trên **các dòng đầu vào của tập học đầu kỳ**. Không dùng nhãn tương lai. Gọi $a$ là trung bình chênh lệch trung vị mới trừ cũ trên tập cố định đó. Với ngày cần dự báo, đặt $d_q$ bằng phân vị mới trừ cũ tại cùng đầu vào. Ta có

$$
d_q = a + (d_{0{,}5}-a) + (d_q-d_{0{,}5}).
$$

Lần lượt đây là phần dịch chung trong một đợt học, phần dịch trung vị phụ thuộc đầu vào và thay đổi khoảng cách từ từng cận tới trung vị. Giữ bản cũ rồi lần lượt thay từng phần bằng phần tương ứng của bản mới. Với ba phần có tám tổ hợp. Mỗi tổ hợp chặn dưới ở 0, tự chỉnh khoảng từ lịch sử sai số của chính nó và chấm trên cùng ngày. Vì pinball không tuyến tính, lấy trung bình mức giảm khi thêm từng phần theo cả sáu thứ tự (giá trị Shapley). Tổng ba đóng góp bằng $G$ từng ngày trước khi làm tròn.

**Đóng góp vào mức giảm pinball sau chỉnh, tính bằng túi**

| Phần thay đổi | Dự báo thẳng | Đủ mức nền | Thẳng trừ đủ nền [95%] |
|---|---:|---:|---:|
| Dịch chung (`shift`) | 0,0292 | −0,0004 | 0,030 [0,016 đến 0,044] |
| Dịch trung vị tùy đầu vào (`conditional`) | 0,0441 | −0,0090 | 0,053 [0,018 đến 0,096] |
| Hai cận quanh trung vị (`spread`) | −0,0052 | 0,0018 | −0,007 [−0,025 đến 0,015] |

Kết quả **không ủng hộ cách giải thích rằng học lại chỉ cộng một hằng số**. Khi dự báo thẳng, cùng một thay đổi của mức nhu cầu có thể khiến mô hình sửa dự báo nhiều ở ngày nhu cầu cao và ít ở ngày thấp. Vì thế đóng góp tùy đầu vào có thể xuất hiện ngay cả khi quan hệ thực giữa thứ trong tuần và nhu cầu vẫn ổn định. Phần này còn phụ thuộc vào tập đầu vào dùng làm mốc, sai số ước lượng và khả năng ngoại suy. Phần hai cận gồm cả thay đổi bất đối xứng. Khoảng của nó chứa 0 ngay cả trước chỉnh khi so hai cách (0,012 [−0,008 đến 0,030]). Chưa đủ căn cứ quy chênh lệch cho biến động của phần dư. Đây là phân rã **thay đổi dự báo**, không xác định nguyên nhân sinh ra nhu cầu.

## Thử cách giải thích nào trên một chuỗi khác?

Trước khi xem kết quả, chủ dữ liệu có thể khóa kỳ đánh giá mới, mốc học, cùng hai mô hình, cách tạo biến hợp lệ tại nơi áp dụng, bốn ô và các phép so. Trước hết tái lập điểm từng ngày của nghiên cứu tại chỗ. Nếu thiết kế gốc khác, báo riêng phép tái lập và phép so đã căn chỉnh. Giữ cùng ngày, số dòng học ban đầu, nhịp học, hiệu chỉnh và cách xử lý ngày thiếu giữa các nhánh. Báo cả $G$ và $G$ chia cho pinball cố định khi mẫu số dương. Muốn so hai chuỗi khác thang đo, lấy hiệu hai tỷ lệ, lấy mẫu lại theo khối trong từng chuỗi và tính lại cả tử lẫn mẫu mỗi lượt. Chỉ lấy mẫu hai chuỗi độc lập khi có cơ sở coi chúng độc lập.

| Giả thuyết cần kiểm tra | Quan sát sẽ làm yếu giả thuyết |
|---|---|
| Học lại chủ yếu bù mức chung mà dự báo cố định bỏ lỡ | Thêm nền không làm giảm lợi ích, phần dịch chung nhỏ và phần tùy đầu vào vẫn giúp qua nhiều kỳ độc lập. |
| Quan hệ với thứ, lịch nghỉ hoặc nhu cầu gần nhất thay đổi | Sau khi khử mức, thay riêng phần tùy đầu vào không cải thiện ở kỳ mới. Bỏ từng nhóm biến đã định trước cũng không làm mất lợi ích. |
| Độ phân tán hoặc độ lệch hai đuôi thay đổi | Giữ trung vị và thay hai cận không giúp ngay cả trước chỉnh, trong khi chỉ thay trung vị vẫn giữ được lợi ích. Nếu chỉ có lợi trước chỉnh, kiểm tra phần mà chỉnh khoảng đã bù. |
| Học lại hưởng lợi từ thêm mẫu hoặc một giai đoạn bất thường | So thêm bản học lại giữ nguyên số nhãn như lần đầu và lặp ở nhiều mốc. Nếu lợi ích vẫn có ở cùng cỡ mẫu và nhiều mốc, hai cách giải thích này yếu đi. |

Khoảng rộng vẫn có thể che khuất tác dụng nhỏ. Cần định trước ngưỡng có ý nghĩa thực tế, kiểm tra độ chính xác của ước lượng và hiệu chỉnh cho các phép so chính. Tuổi mô hình, mức nhiễu, độ dài chuỗi, lựa chọn thông số và cách ghi nhận cũng có thể khác. Không suy từ tên chế phẩm ra cơ chế.

## Tái lập và giới hạn kiểm tra

- [Chương trình](../tools/probe_retraining.py) chạy trên mã nền `ef7c869`, dùng bộ biến và thông số T5 đã dò cho cách có mức nền. Dự báo trước một ngày, học từ 30/01/2016 đến hôm trước mốc học. Mỗi năm bắt đầu lại vào 01/01, khởi động riêng 112 ngày trước đó, mỗi đoạn có lịch học riêng. Mô hình cố định và học lại dùng chung lần học đầu mỗi đoạn. Khoảng đã chỉnh có thể khác ngay đầu năm do 56 sai số thật từ đoạn khởi động. Không đổi mô hình, không dùng cổng chặn học lại. Ngày 01/03/2019 dùng số tuần trước trong lịch sử và thời tiết gần nhất, loại khỏi nhãn học, chỉnh khoảng và chấm.
- Chấm pinball trung bình các phân vị 10%, 50%, 90%. Lấy trung bình theo ngày của hai mô hình rồi lấy mẫu cặp 10.000 lần theo khối liên tục trong từng năm, không qua ngày khuyết, hạt giống 42 và 43 theo thứ tự năm. Gộp theo 365 và 364 ngày. Không hiệu chỉnh nhiều phép so cho bảng mới. Khoảng mô tả của hiệu trước chỉnh [0,048 đến 0,162] hơi khác khoảng T5 dùng 50.000 lượt. Xem [CSV công khai](../reports/thesis_study/mechanism/platelets.csv) cho từng năm, mô hình, điểm gốc, điểm đã chỉnh và khoảng gộp với khối 7, 14, 28 ngày.
- Chương trình kiểm SHA-256 theo [T5](../reports/thesis_study/robustness/T5/result.yaml), kiểm ngày rồi đối chiếu điểm từng ngày. Sai lệch tuyệt đối lớn nhất là $5{,}95 \times 10^{-13}$ trên 5.832 điểm [T5 trước chỉnh](../reports/thesis_study/robustness/T5/daily_losses.csv) và $4{,}62 \times 10^{-14}$ trên 2.916 điểm [T3 sau chỉnh](../reports/thesis_study/robustness/T3/daily_losses.csv) của S2 và B cho hai mô hình có mức nền, dưới ngưỡng $10^{-8}$. Đây là đối chiếu điểm, chưa kiểm lại từng phân vị qua hệ thống hằng đêm. [Kiểm thử nhân tạo](../tests/test_probe_retraining.py) thay riêng từng thành phần, nhãn điền và tương lai tại mốc học lại. Không dùng số giả làm bằng chứng về chuỗi nào.

Sau khi [chuẩn bị dữ liệu công khai](tai-lap.md), chạy từ thư mục gốc với môi trường Python của dự án.

```bash
export PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python tools/probe_retraining.py data/external/All16-19_feature+demand.csv > /tmp/platelets.csv
python -m pytest -q tests/test_probe_retraining.py tests/test_robustness_study.py
```

Lệnh trên chỉ nhận đúng tệp công khai. Người có thẩm quyền có thể dùng hàm `probe(frame, gaps, spec, start, end)` trong bộ nhớ ở môi trường riêng, mỗi lần cho một mô hình phân vị và một kỳ. Bảng `frame` cần chỉ mục ngày liên tục, cột `y` đã điền, các biến chỉ dùng thông tin sẵn có trước khi dự báo và lịch sử đủ dài trước khởi động. `gaps` liệt kê mọi ngày thiếu nhãn, kể cả trong tập học. Với cấu trúc mô hình như T5, `variants(spec)` tạo bốn ô từ đặc tả có mức nền. Hàm trả điểm và đóng góp theo ngày, không ghi tệp. Giữ dữ liệu và mọi kết quả riêng ngoài kho mã. Chưa chạy phép phân rã trên dữ liệu bệnh viện.
