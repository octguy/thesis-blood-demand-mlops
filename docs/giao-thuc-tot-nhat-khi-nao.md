# Giá trị nào tốt nhất, và khi nào?

Viết ngày 01/01/2027, **trước khi có điểm nào** của thí nghiệm này.

## Vì sao làm

Phần lớn con số trong hệ thống được giữ vì "không giá trị nào khác tốt hơn rõ" trên một năm của một chuỗi khá ổn định ([so-can-cu.md](so-can-cu.md)). Như vậy mới chỉ biết chúng chấp nhận được. Thí nghiệm này hỏi: mỗi giá trị tốt nhất **khi nhu cầu thay đổi kiểu nào**, và giá trị đang dùng thua bao nhiêu khi nó không phải tốt nhất.

Hệ thống trên AWS không đổi theo kết quả. Nếu giá trị đang dùng thua, khóa luận ghi là thua.

## Năm lựa chọn

Mỗi lần chỉ đổi một lựa chọn, các lựa chọn khác giữ như hệ thống. Riêng baseline và đoạn dữ liệu để học được đổi cùng nhau, vì cả hai cùng quyết định mô hình quên nhanh hay chậm.

| Lựa chọn | Đang dùng | So với |
|---|---|---|
| Baseline: trung bình bao nhiêu ngày gần nhất | 90 | không có, 28, 180, 365 |
| Mỗi lần retrain học từ bao nhiêu dữ liệu | tất cả | 180, 365, 730 ngày gần nhất |
| Bao lâu retrain một lần | 90 ngày | không bao giờ, 28, 180 |
| Khi nào so lại bảy mô hình | 7 trong 28 ngày vượt cận trên | không bao giờ; 5; 9; 7 ngày vượt cận trên **hoặc** 7 ngày dưới cận dưới; cứ 28 ngày so một lần, không cần cảnh báo |
| Chỉnh khoảng theo bao nhiêu sai số gần nhất | 56 | không chỉnh, 28, 112 |

Baseline × đoạn dữ liệu: đủ năm mức baseline với "tất cả" và 365 ngày; 180 và 730 ngày chỉ thử với baseline 90.

## Bảy tình huống

Chuỗi giả lập theo cách của `tools/run_false_alarms.py`: mức 65 túi, nhịp tuần của tiểu cầu, cộng các tuần sai số thật bốc ngẫu nhiên từ tiểu cầu 2016–2017 (bỏ các tuần gần ngày lễ). Ba năm để học, một năm để chấm. Không có thời tiết.

| Tình huống | Thay đổi |
|---|---|
| Ổn định | Không có |
| Tăng dần | 14% mỗi năm, suốt bốn năm (tiểu cầu tăng 14%, 9%, 15%) |
| Tăng đột ngột | +30% từ ngày thay đổi |
| Giảm đột ngột | −40% từ ngày thay đổi |
| Đổi nhịp tuần | Cuối tuần −20% mức chung, thứ Ba và thứ Tư +20%, như Mục 7 của khóa luận |
| Tăng tạm thời | +30% trong 30 ngày rồi trở lại |
| Dao động mạnh hơn | Phần sai số nhân 1,6 |

Ngày thay đổi được bốc ngẫu nhiên từ ngày 15 đến ngày 180 của năm chấm, để không lựa chọn nào gặp may vì lịch retrain. Mỗi tình huống **40 chuỗi**, hạt giống 0 đến 39; cùng hạt giống thì cùng sai số và cùng ngày thay đổi ở mọi tình huống. Không thêm chuỗi sau khi thấy điểm.

## Cách chấm

- Điểm: pinball trung bình của khoảng người dùng thấy, trên cả năm chấm.
- Mỗi lựa chọn được tính **trung bình trên cả bảy mô hình**, để kết luận không phụ thuộc vào việc bắt đầu bằng mô hình nào. Baseline, đoạn dữ liệu, nhịp retrain và chỉnh khoảng: mỗi mô hình chạy cả năm, không thay mô hình. Lựa chọn "khi nào so lại": chạy đủ quy trình thay mô hình, lần lượt bắt đầu từ từng mô hình.
- **Kém bao nhiêu** = điểm của giá trị đó so với giá trị thấp nhất trong cùng tình huống, tính bằng phần trăm.
- Mỗi chuỗi là một quan sát độc lập. Khoảng tin cậy 95% và p lấy từ phép t ghép cặp trên 40 chuỗi, hiệu chỉnh Holm trong từng lựa chọn (mọi giá trị khác × bảy tình huống).

## Quy tắc đọc kết quả

Với đủ nhiều chuỗi giả lập, chênh lệch nhỏ đến đâu cũng thành "rõ rệt". Vì vậy cần thêm một mức đáng kể, chọn theo quy ước: **1%**. Báo kèm kết quả khi dùng 0,5% và 2%.

1. *Ngang nhau*: kém giá trị thấp nhất không quá 1%.
2. *Thua đáng kể*: kém hơn 1%, khoảng tin cậy không chứa 0 và p Holm dưới 0,05.
3. *An toàn nhất*: giá trị có mức kém **lớn nhất trong bảy tình huống** là nhỏ nhất.
4. Giá trị đang dùng được gọi là **lựa chọn an toàn** nếu mức kém lớn nhất của nó không quá mức của giá trị an toàn nhất cộng 1 điểm phần trăm. Nếu không, khóa luận viết rõ giá trị nào an toàn hơn.
5. Một câu cho mỗi lựa chọn: tốt nhất khi nào, thua khi nào và bao nhiêu, vì sao dùng.

Mô tả thêm, không kiểm định: nếu mỗi năm có khả năng *k* xảy ra một thay đổi đột ngột, *k* phải lớn đến đâu thì giá trị khác mới đáng dùng hơn.

## Bổ sung: hai lựa chọn chưa từng được so

Thêm ngày 01/01/2027, trước khi có điểm của phần này và trước khi đọc điểm của các phần trên.

**Hỏi lại khi số quá thấp.** Hệ thống hỏi khi số mới dưới 1/5 trung bình 90 ngày. Mức này lấy đối xứng với giới hạn trên, chưa có phép so nào. So 1/2, 1/3, 1/4, 1/5, 1/6, 1/8 và 1/10 trên các ngày 2016–2018:
- *Dừng thừa*: số ngày thật bị hỏi, dù số đúng.
- *Bắt được*: số ngày bị hỏi nếu số của ngày đó bị gõ thiếu chữ số cuối.

Giá trị đang dùng *có căn cứ* nếu không mức nào vừa dừng thừa ít hơn hoặc bằng, vừa bắt được nhiều hơn.

**Chỉnh khoảng đều hai phía.** Hệ thống nới hai cận cùng một lượng. Cách kia là chỉnh riêng từng cận theo sai số của cận đó, cũng từ 56 ngày gần nhất. So trên các chuỗi thật, trung bình bảy mô hình, với mức đáng kể 1% và bootstrap khối 28 ngày như trên; báo kèm tỷ lệ nằm trong khoảng và tỷ lệ vượt cận trên.

## Đối chiếu với dữ liệu thật

Giả lập chỉ đáng tin nếu nó đoán đúng trên dữ liệu thật. Ghép trước khi chạy:

| Chuỗi thật | Ghép với |
|---|---|
| Tiểu cầu 2018, tiểu cầu 2019 | Tăng dần |
| Xe buýt, tàu 2018–2019; điện 2018–2019, 2020–2022 | Ổn định |
| Xe buýt, tàu 2020–2022 | Giảm đột ngột |

*Đoán đúng* khi giá trị thấp nhất trong tình huống được ghép kém giá trị thấp nhất trên chuỗi thật không quá 1%. Báo cả số lần đoán đúng lẫn sai. Khoảng tin cậy của chuỗi thật dùng bootstrap khối 28 ngày.

## Điều đã biết trước

- Mọi chuỗi thật ở đây đã được xem trong các nghiên cứu trước, nên phần đối chiếu không phải phép thử trên dữ liệu mới.
- Một phép thử nhỏ cùng ngày, với một mô hình rút gọn và chuỗi tự chế, cho thấy baseline 90 ngày không tốt nhất ở tình huống nào nhưng cũng không thua nhiều, và nhịp tuần đổi thì học 365 ngày tốt hơn. Các tình huống trên được lấy từ phép thử đó.
- "An toàn nhất" phụ thuộc vào danh sách tình huống. Thêm hay bớt một tình huống có thể đổi kết quả.
- Siêu tham số và feature của bảy mô hình đã được chọn với baseline 90 ngày và học từ tất cả dữ liệu, nên giá trị đang dùng có thể được lợi một chút.

## Chạy lại

```bash
PYTHONPATH=src:tools python tools/run_best_when.py simulate CSV --out KET-QUA
PYTHONPATH=src:tools python tools/run_best_when.py real CSV TRANSPORT --out KET-QUA
PYTHONPATH=src:tools python tools/report_best_when.py KET-QUA --out reports/thesis_study/best_when
PYTHONPATH=src:tools python tools/run_small_choices.py CSV KET-QUA --out reports/thesis_study/best_when
```
