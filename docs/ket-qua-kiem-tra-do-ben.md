# Kết quả kiểm tra độ bền của phương pháp

Các phép thử dự báo ngoài T10 dùng chuỗi nhu cầu tiểu cầu hằng ngày của Zenodo 14651033. Nhóm đã biết kết quả chính của tiểu cầu năm 2018 và 2019 trước khi viết [giao thức kiểm tra độ bền](giao-thuc-kiem-tra-do-ben.md). Các phép thử này không thay đổi cấu hình vận hành.

## 1. Tóm tắt

**Chỉ T5 còn rõ sau hiệu chỉnh Holm.** Trên hai mô hình dự báo tiểu cầu được thử, huấn luyện lại giúp nhiều hơn khi dự báo thẳng nhu cầu. Khi dự báo phần lệch so với trung bình 90 ngày, lợi ích của huấn luyện lại chưa rõ.

| Câu hỏi | Kết quả |
| --- | --- |
| T1. Chọn thiết lập lần lượt có bỏ sót phương án tốt hơn? | Thiết lập đang dùng đứng thứ 10/186 năm 2018. Ô đứng đầu năm đó chưa cho thấy lợi ích rõ khi chuyển sang năm 2019. |
| T2. Phần nào của C có ích? | Chỉnh khoảng đưa độ phủ gần mục tiêu 80%. Chưa thấy phần nào giảm rõ điểm phạt dự báo trung bình của bảy mô hình. |
| T3. Đổi mô hình có ích khi nào? | Năm 2018 chỉ thấy lợi ích rõ theo từng mô hình khi bắt đầu từ LightGBM hoặc XGBoost. Các lần đổi cùng thuộc một đợt. Năm 2019 chưa thấy lợi ích rõ. |
| T3. Có thể lấy trung bình đều bảy dự báo? | Chưa phân biệt được cách này với C bắt đầu từ hồi quy phân vị. |
| T4. Mô hình cũ có kém đi? | Chưa tách được tuổi mô hình khỏi năm quan sát. Học trên toàn bộ quá khứ có lợi hơn chỉ học trên 337 ngày gần nhất. |
| T5. Mức nền có vai trò gì? | Lợi ích của huấn luyện lại giảm 0,100 túi khi có mức nền. |
| T6. Nghiên cứu phát hiện được khác biệt cỡ nào? | Năm 2019, mức giảm có thể phát hiện với xác suất 80% là 3,0–3,7% khi so với A và 0,8–1,7% cho C so với B hoặc B so với S2. |
| T7. Nếu lỗi dữ liệu hiếm thì sao? | Trong kịch bản không lỗi năm 2019, C bớt 51 thao tác so với A kiểm tra hằng tuần. |
| T8. Lỗi phần mềm được bắt ở đâu? | Đang thử lỗi phần mềm. Chưa có kết luận về nơi phát hiện lỗi. |
| T9. Khoảng dự báo có đáng tin? | Năm 2019, độ phủ của A là 72,3%, của C là 79,7%. Độ phủ không đều giữa các ngày trong tuần. |
| T10. Có cần huấn luyện lại với hồng cầu? | Huấn luyện lại giảm rõ pinball. Chưa đủ bằng chứng về độ phủ. Không xảy ra lần đổi mô hình nào. |
| T11. Phản ứng nhanh hơn có giúp không? | Chưa thấy lợi ích rõ của việc cảnh báo sớm hơn hoặc huấn luyện lại ngay. |
| T12. Có nên chọn lại biến? | Bộ biến phụ thuộc mạnh vào năm chọn. Khi lấy mẫu lại năm 2017, tỷ lệ chọn đúng bộ đang dùng chỉ từ 8,5% đến 34,2% tùy mô hình. Không thêm chức năng chọn lại biến theo cảnh báo, kể cả ở trạng thái tắt. Không khuyến nghị bật. |
| O2. Mất bao lâu để phục hồi? | Chưa có báo cáo hoàn chỉnh về thời gian phục hồi. |

**Kết luận chung có thể bảo vệ.** Lợi ích của huấn luyện lại phụ thuộc vào chuỗi. Trên tiểu cầu, khi đã có mức nền tự cập nhật thì lợi ích tăng thêm chưa rõ. Trên hồng cầu tại bệnh viện, pinball giảm rõ. Hệ thống cần đo liên tục hiệu quả từng bước.

## 2. Cách làm chung cho tiểu cầu

Giao thức được khóa lúc 14:48 UTC ngày 27/12/2026 sau hai lượt rà soát độc lập (28 điểm rồi 8 điểm, theo giao thức). Nhóm đã sửa nguy cơ dùng dữ liệu tương lai và một phép so thiên vị cho C trước khi chạy.

Nhóm phát lại năm cách vận hành trên 2018 và 2019. Sai lệch lớn nhất so với dự báo đã lưu là 2,84e-14 túi. Ngày 01/03/2019 thiếu số thật. Giá trị của tuần trước chỉ dùng để tạo biến cho ngày sau. Ngày khuyết bị loại khi học, chỉnh khoảng, chấm và đếm ngày.

- **A** giữ nguyên mô hình, không chỉnh khoảng. **S1** thêm kiểm tra dữ liệu. **S2** thêm chỉnh khoảng dựa trên 56 sai số gần nhất.
- **B** thêm huấn luyện lại mỗi 90 ngày. **C** còn theo dõi số ngày vượt cận trên. Khi có ít nhất 7 ngày vượt cận trong 28 ngày, hệ thống có thể so bảy mô hình. Ứng viên phải qua 28 ngày chạy thử song song trước khi thay mô hình đang dùng.
- **Pinball** là điểm phạt dự báo phân vị, tính bằng túi. Điểm càng thấp càng tốt. Nhóm lấy trung bình ba phân vị 10%, 50% và 90% sau chỉnh khoảng, trừ T5 và T12.1–T12.5 dùng điểm trước chỉnh. **Chênh lệch dương có lợi cho phương án nêu trước.**
- **Độ phủ** là tỷ lệ ngày nhu cầu nằm trong khoảng dự báo. **Trung bình bảy mô hình khởi đầu** là trung bình điểm từng ngày của bảy lần chạy. Cách này khác với lấy trung bình dự báo rồi mới chấm.

Khoảng trong ngoặc vuông là khoảng tin cậy 95%. Nhóm lấy mẫu lại theo cặp bằng khối 14 ngày liên tiếp, riêng từng năm, rồi tính trung bình theo số ngày. Các khối không qua ngày thiếu. Tệp kết quả có thêm khối 7 và 28 ngày. Các bảng điểm còn ghi sai số tuyệt đối trung bình, độ phủ và độ rộng. T2–T4 có điểm riêng của hai cận và điểm Winkler, tính cả độ rộng lẫn phần vượt khoảng.

Sáu phép ★ dùng 50.000 lần lấy mẫu lại. Kết luận dựa vào p hai phía đã hiệu chỉnh Holm ở mức 5%. Các đối chiếu khác chỉ để mô tả, thường dùng 10.000 lần và gọi là rõ nếu khoảng không chứa 0. T6 ghi riêng các hiệu chỉnh cho nghiên cứu cũ. Chưa phân biệt được vẫn có thể có nghĩa là dữ liệu quá ít.

## 3. Kết quả từng phép thử

### Sáu phép so chính ★

Mỗi phép lấy trung bình bảy mô hình khởi đầu, riêng T5 lấy trung bình hai mô hình. Nhóm tính p từ độ lệch của từng mẫu so với trung bình các mẫu. Phép kiểm tra bổ sung dùng khối vòng nối cuối năm với đầu năm trên các ngày có điểm. Cách này cho mỗi ngày cơ hội được chọn như nhau.

| Phép | So sánh | Ngày | Chênh lệch [95%] | p | p Holm | p vòng | p vòng Holm | Kết luận chính |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| T1 | Ô tốt nhất 2018 so với thiết lập đang dùng, chấm năm 2019 | 364 | 0,010 [−0,020; 0,029] | 0,40475 | 1,00000 | 0,40745 | 1,00000 | chưa đủ bằng chứng |
| T3 | C so với B năm 2019 | 364 | −0,011 [−0,045; 0,014] | 0,46955 | 1,00000 | 0,45431 | 1,00000 | chưa đủ bằng chứng |
| T4-B | B so với S2, chạy liên tục, gộp 2018–2019 | 729 | 0,012 [−0,022; 0,043] | 0,48771 | 1,00000 | 0,48779 | 1,00000 | chưa đủ bằng chứng |
| T4-C | C so với B, chạy liên tục, gộp 2018–2019 | 729 | 0,008 [−0,036; 0,052] | 0,72407 | 1,00000 | 0,72217 | 1,00000 | chưa đủ bằng chứng |
| T5 | Lợi ích huấn luyện lại khi bỏ mức nền trừ đi lợi ích khi có mức nền, gộp 2018–2019 | 729 | 0,100 [0,049; 0,161] | 0,00094 | 0,00564 | 0,00086 | 0,00516 | có lợi rõ |
| T12 | Bộ chọn trên 2017 so với hai biến đầu, chấm năm 2019 | 364 | 0,066 [0,008; 0,129] | 0,03392 | 0,16960 | 0,03570 | 0,17850 | chưa đủ bằng chứng |

Chỉ T5 còn rõ với cả hai cách lấy mẫu. Ở T12, khoảng riêng nằm trên 0 nhưng p tăng từ 0,03392 lên 0,16960 sau hiệu chỉnh. Vì vậy chưa đủ bằng chứng cho lợi ích của bộ chọn trên 2017.

*Tệp:* `stars/comparisons.csv` và `daily_losses.csv` của từng phép.

### T1. Toàn bộ 216 tổ hợp thiết lập

**Câu hỏi.** Nhịp huấn luyện lại, mức cảnh báo và số ngày chạy thử được chọn lần lượt. Nếu thử mọi tổ hợp thì có ra thiết lập tốt hơn không?

**Cách làm.** Nhịp {1, 3, 7, 30, 90, không} × cảnh báo {không, 4, 5, 6, 7, 8 trong 28 ngày} × chạy thử {0, 7, 14, 21, 28, 42 ngày}. Khi tắt cảnh báo, thời gian chạy thử không ảnh hưởng kết quả. Mỗi ô là trung bình bảy mô hình khởi đầu.

**Bảng T1a. Thiết lập đang dùng (90, 7, 28) so với toàn bộ lưới**

| Chỉ tiêu | 2018 | 2019 |
| --- | ---: | ---: |
| Pinball tốt nhất và kém nhất trong lưới | 3,935 – 4,073 | 4,745 – 4,848 |
| Chênh giữa tốt nhất và kém nhất | 3,5% | 2,2% |
| Pinball của thiết lập đang dùng | 3,946 | 4,796 |
| Kém ô tốt nhất | 0,27% | 1,07% |
| Thứ hạng trong lưới | 10 | 81 |

Năm 2018, 129 trong 186 ô không kém rõ so với ô tốt nhất. Tương quan hạng (Spearman) giữa hai năm chỉ là **0,14**.

**Bảng T1b. Năm ô tốt nhất mỗi năm** (nhịp, cảnh báo, chạy thử)

| Hạng | 2018 | Pinball | 2019 | Pinball |
| ---: | --- | ---: | --- | ---: |
| 1 | (không, 4, 14) | 3,9351 | (không, 5, 14) | 4,7454 |
| 2 | (90, 7, 0) | 3,9356 | (không, 5, 42) | 4,7497 |
| 3 | (90, 5, 42) | 3,9372 | (không, 5, 21) | 4,7515 |
| 4 | (không, 7, 21) | 3,9400 | (không, 5, 28) | 4,7546 |
| 5 | (90, 7, 7) | 3,9419 | (không, 7, 42) | 4,7547 |

**Bảng T1c. Ô đứng đầu năm 2018 có còn đứng đầu năm 2019 không?** Chênh lệch với thiết lập đang dùng, chấm trên 2019

| Ô được chọn trên 2018 | Hạng năm 2019 | Chênh lệch [95%] | Kết luận |
| --- | ---: | ---: | --- |
| ★ Tốt nhất (không, 4, 14) | 44 | 0,010 [−0,020; 0,029] | chưa đủ bằng chứng |
| Tốt nhất khi chạy thử từ 28 ngày (90, 5, 42) | 135 | −0,017 [−0,037; −0,002] | kém rõ |

**Bảng T1d. Phần đóng góp vào khác biệt giữa các ô có cảnh báo** (tỷ lệ tổng bình phương)

| Thành phần | 2018 | 2019 |
| --- | ---: | ---: |
| Nhịp huấn luyện lại | 7,8% | 20,9% |
| Mức cảnh báo | 13,4% | 21,0% |
| Số ngày chạy thử | 17,3% | 19,5% |
| Nhịp × cảnh báo | 13,1% | 9,5% |
| Nhịp × chạy thử | 5,0% | 4,7% |
| Cảnh báo × chạy thử | 24,6% | 10,3% |
| Cả ba | 18,7% | 14,0% |

**Bảng T1e. Có cảnh báo so với không cảnh báo**. Trung bình qua các mức cảnh báo và thời gian chạy thử.

| Nhịp (ngày) | 2018 | 2019 |
| --- | ---: | ---: |
| Không huấn luyện lại | 0,002 | −0,009 |
| 1 | 0,012 | −0,020 |
| 3 | 0,005 | −0,015 |
| 7 | 0,002 | −0,013 |
| 30 | 0,008 | −0,020 |
| 90 | 0,004 | −0,018 |

Các tương tác chiếm 61,4% tổng bình phương năm 2018 và 38,6% năm 2019. Tỷ lệ này mô tả sự khác nhau trong một lưới có biên độ nhỏ.

**Câu có thể dùng.** Ô tốt nhất năm 2018 chỉ đứng thứ 44 năm sau. Chưa thấy lợi ích rõ khi chuyển sang ô đó. Thiết lập đang dùng được chọn trên 2018 nên có lợi thế trong năm này. Lưới chỉ chấm trên dữ liệu đúng và không đo khả năng chặn mô hình hỏng.

*Tệp:* `T1/grid.csv`, `T1/transfer.csv`, `T1/anova.csv`, `T1/alert_on_off.csv`.

### T2. Phần nào của C tạo ra khác biệt?

**Cách làm.** Tám tổ hợp có hoặc không của ba phần. Tác động của một phần là trung bình chênh lệch giữa có và không có nó, qua bốn tổ hợp của hai phần kia. Trung bình bảy mô hình khởi đầu.

**Bảng T2. Tác động đến pinball** (dương là có lợi)

| Phần | 2018 | 2019 |
| --- | ---: | ---: |
| Chỉnh khoảng mỗi đêm | −0,012 [−0,037; 0,013] | 0,058 [−0,030; 0,217] |
| Huấn luyện lại 90 ngày | −0,001 [−0,018; 0,014] | −0,014 [−0,040; 0,006] |
| Cảnh báo và đổi mô hình | 0,031 [−0,003; 0,078] | −0,013 [−0,039; 0,009] |

Độ phủ trung bình khi **không** chỉnh khoảng là 75,4% (2018) và 72,5% (2019). Khi **có** chỉnh, độ phủ lần lượt là 79,4% và 79,2%. Mục tiêu là 80%.

**Câu có thể dùng.** Chỉnh khoảng đưa độ phủ trung bình gần mục tiêu hơn. Các khoảng tin cậy của tác động lên pinball đều chứa 0.

*Tệp:* `T2/effects.csv`, `T2/scores.csv`.

### T3. C có giúp khi bắt đầu từ mô hình khác?

Ở mỗi năm, nhóm lần lượt chạy B và C từ từng mô hình. Cả hai cùng huấn luyện lại mỗi 90 ngày. C có thêm cảnh báo và đổi mô hình.

**Bảng T3a. C so với B**. Phép ★ dùng trung bình cả bảy mô hình năm 2019.

| Mô hình khởi đầu | 2018 | 2019 |
| --- | ---: | ---: |
| **Trung bình cả bảy** | 0,040 [0,006; 0,088] | −0,011 [−0,045; 0,014] |
| Trừ hồi quy phân vị | 0,047 [0,007; 0,103] | −0,011 [−0,042; 0,011] |
| Hồi quy Ridge | 0,012 [−0,033; 0,069] | 0,000 [0,000; 0,000] |
| Hồi quy Lasso | 0,000 [0,000; 0,000] | 0,004 [0,000; 0,012] |
| Hồi quy Elastic Net | 0,038 [−0,032; 0,127] | 0,004 [−0,067; 0,076] |
| Hồi quy phân vị | 0,000 [0,000; 0,000] | −0,011 [−0,077; 0,046] |
| Cây tăng cường theo biểu đồ tần số | 0,000 [0,000; 0,000] | −0,075 [−0,207; 0,008] |
| LightGBM | 0,102 [0,030; 0,200] | 0,000 [0,000; 0,000] |
| XGBoost | 0,130 [0,027; 0,273] | 0,000 [0,000; 0,000] |

Năm 2018, chỉ LightGBM và XGBoost có lợi rõ khi xét riêng từng mô hình. Hồi quy Ridge và Elastic Net cũng có điểm tốt hơn nhưng khoảng còn chứa 0. Năm 2019 chưa thấy lợi ích rõ sau hiệu chỉnh.

**Bảng T3b. Mọi lần C đổi mô hình**

| Ngày | Bắt đầu từ | Mô hình cũ | Mô hình mới | Số ngày theo dõi | Pinball cũ | Pinball mới | Đúng hướng? |
| --- | --- | --- | --- | ---: | ---: | ---: | --- |
| 2018-05-09 | Hồi quy Elastic Net | Hồi quy Elastic Net | Hồi quy phân vị | 90 | 3,808 | 3,753 | có |
| 2018-05-09 | LightGBM | LightGBM | Hồi quy phân vị | 90 | 3,943 | 3,753 | có |
| 2018-05-09 | XGBoost | XGBoost | Hồi quy phân vị | 90 | 3,936 | 3,753 | có |
| 2018-05-10 | Hồi quy Ridge | Hồi quy Ridge | Hồi quy phân vị | 90 | 3,813 | 3,766 | có |
| 2019-03-04 | Hồi quy Elastic Net | Hồi quy Elastic Net | Hồi quy Lasso | 90 | 4,244 | 4,228 | có |
| 2019-09-20 | Hồi quy phân vị | Hồi quy phân vị | Hồi quy Lasso | 90 | 5,769 | 5,809 | không |
| 2019-11-29 | Cây tăng cường theo biểu đồ tần số | Cây tăng cường theo biểu đồ tần số | Hồi quy Ridge | 33 | 7,674 | 8,498 | chưa đủ 90 ngày |
| 2019-12-19 | Hồi quy Lasso | Hồi quy Lasso | Hồi quy Ridge | 13 | 4,326 | 4,204 | chưa đủ 90 ngày |
| 2019-12-19 | Hồi quy Elastic Net | Hồi quy Lasso | Hồi quy Ridge | 13 | 4,326 | 4,204 | chưa đủ 90 ngày |
| 2019-12-19 | Hồi quy phân vị | Hồi quy Lasso | Hồi quy Ridge | 13 | 4,326 | 4,204 | chưa đủ 90 ngày |

Nhóm theo dõi riêng mô hình cũ và mới trong 90 ngày chấm được. Đổi đúng hướng nếu điểm mới thấp hơn. Các lần chuyển đến cùng một mô hình trong vòng 14 ngày từ lần đầu tính là một đợt. Có 10 lần đổi, thuộc 1 đợt năm 2018 và 4 đợt năm 2019. Có 5/6 lần đủ ngày đi đúng hướng. Tính theo điểm trung bình từng đợt thì có 2/3 đợt đúng hướng.

Nếu áp dụng cổng kiểm tra trước khi dùng mô hình vừa học lại, cổng sẽ chặn 0/56 lần.

#### Mốc đơn giản bằng cách lấy trung bình đều bảy mô hình

Lấy trung bình dự báo ở từng phân vị rồi chỉnh khoảng như B. Cách này vẫn phải chạy cả bảy mô hình mỗi đêm, nhưng không cần chọn mô hình thay thế.

**Bảng T3c. Trung bình đều so với các cách vận hành**

| Mốc đối chiếu | 2018 | 2019 | Gộp |
| --- | ---: | ---: | ---: |
| C bắt đầu từ hồi quy phân vị | −0,039 [−0,109; 0,016] | 0,046 [−0,045; 0,166] | 0,004 [−0,056; 0,065] |
| C, trung bình bảy lần chạy | −0,011 [−0,066; 0,030] | 0,071 [0,029; 0,140] | 0,030 [−0,007; 0,067] |
| B, trung bình bảy lần chạy | 0,029 [0,012; 0,049] | 0,060 [0,038; 0,097] | 0,044 [0,029; 0,064] |

Trung bình đều có pinball 3,957 năm 2018 và 4,725 năm 2019. Độ phủ lần lượt là 80,0% và 79,9%.

**Câu có thể dùng.** Chưa phân biệt được trung bình đều với C bắt đầu từ hồi quy phân vị. Do tính lồi của hàm pinball, điểm của trung bình các dự báo không vượt trung bình điểm của chính các dự báo ấy trước khi chỉnh khoảng. Khi chỉnh riêng từng khoảng hoặc khi C đổi mô hình, bất đẳng thức đó không còn bảo đảm thứ tự điểm.

*Tệp:* `T3/comparisons.csv`, `T3/scores.csv`, `T3/switches.csv`, `T3/events.csv`, `T3/gate_2018.csv`, `T3/gate_2019.csv`.

### T4. Một mô hình để càng lâu có càng kém không?

**Cách làm.** Bảy mô hình chỉ học đến hết 31/12/2016, rồi chạy liền ba năm 2017 đến 2019. So việc để nguyên (có chỉnh khoảng), huấn luyện lại 90 ngày (B), C, và huấn luyện lại nhưng chỉ nhớ 337 ngày gần nhất.

**Bảng T4a. Chênh lệch theo năm** (trung bình bảy mô hình)

| So sánh | 2017 (năm thứ 1) | 2018 (năm thứ 2) | 2019 (năm thứ 3) | Gộp 2018–2019 |
| --- | ---: | ---: | ---: | ---: |
| Huấn luyện lại 90 ngày (B) so với để nguyên | 0,005 [−0,019; 0,030] | 0,001 [−0,050; 0,037] | 0,023 [−0,021; 0,074] | 0,012 [−0,022; 0,043] |
| C so với B | −0,005 [−0,030; 0,012] | 0,036 [0,002; 0,087] | −0,021 [−0,110; 0,048] | 0,008 [−0,036; 0,052] |
| C so với để nguyên | 0,000 [−0,026; 0,023] | 0,037 [−0,008; 0,082] | 0,002 [−0,078; 0,077] | 0,019 [−0,024; 0,064] |
| B học toàn bộ quá khứ so với B chỉ nhớ 337 ngày | 0,044 [0,009; 0,080] | 0,106 [0,030; 0,192] | 0,096 [0,050; 0,141] | 0,101 [0,056; 0,148] |
| Chỉ nhớ 337 ngày so với để nguyên | −0,039 [−0,090; 0,011] | −0,106 [−0,229; −0,006] | −0,074 [−0,137; −0,001] | −0,090 [−0,158; −0,026] |
| Trung bình đều so với C | 0,034 [0,008; 0,071] | −0,004 [−0,058; 0,031] | 0,082 [−0,002; 0,199] | 0,039 [−0,013; 0,095] |

**Bảng T4b. Độ phủ của khoảng 80%**

| Cách | 2017 | 2018 | 2019 |
| --- | ---: | ---: | ---: |
| Để nguyên, không chỉnh khoảng | 82,2% | 76,3% | 73,0% |
| Để nguyên, có chỉnh khoảng | 81,4% | 79,2% | 79,7% |
| B | 81,1% | 79,3% | 79,4% |
| C | 80,9% | 79,8% | 79,4% |

Nhóm chỉ có dữ liệu học từ 30/01 đến 31/12/2016 cho lần đầu. Năm 2017 đã dùng để chọn biến và thông số. Khi bước sang 2018, C giữ lịch sử điều chỉnh và mô hình đã chọn.

C đổi mô hình 17 lần trong 6 đợt độc lập. Có 4/10 lần và 2/4 đợt đủ ngày đi đúng hướng. Cổng kiểm tra sẽ chặn 3/84 lần huấn luyện lại.

**Câu có thể dùng.** Sau hiệu chỉnh, chưa phân biệt được B với S2 hoặc C với B khi gộp hai năm cuối. Không chỉnh khoảng thì độ phủ giảm qua các năm. Tuổi mô hình tăng cùng năm lịch nên chưa thể tách hai tác động. Trong phép so mô tả, B học trên toàn bộ quá khứ có lợi rõ so với chỉ học 337 ngày gần nhất.

*Tệp:* `T4/comparisons.csv`, `T4/scores.csv`, `T4/switches.csv`, `T4/gate_2017.csv`.

### T5. Mức nền 90 ngày thay đổi lợi ích của huấn luyện lại ra sao?

**Câu hỏi.** Các mô hình tiểu cầu dự báo **phần lệch** so với trung bình 90 ngày gần nhất, rồi cộng lại trung bình đó. Trung bình này tự đổi mỗi đêm. Mức nền này có làm giảm lợi ích của việc huấn luyện lại trên chuỗi tiểu cầu không?

**Cách làm.** Hai mô hình, hai cách đặt bài toán: có mức nền như hiện nay, và dự báo thẳng nhu cầu. Với mỗi cách, so huấn luyện lại 90 ngày với không huấn luyện lại. Pinball trước khi chỉnh khoảng.

**Bảng T5a. Lợi ích của huấn luyện lại 90 ngày so với không huấn luyện lại**

| Mô hình | 2018 | 2019 | Gộp |
| --- | ---: | ---: | ---: |
| **Trung bình hai mô hình**, **không có** mức nền | 0,077 [0,021; 0,130] | 0,108 [0,028; 0,218] | 0,092 [0,039; 0,152] |
| **Trung bình hai mô hình**, **có** mức nền | 0,009 [−0,019; 0,029] | −0,024 [−0,047; −0,006] | −0,007 [−0,026; 0,005] |
| Hồi quy phân vị (tuyến tính), **không có** mức nền | 0,039 [0,004; 0,072] | 0,079 [0,015; 0,162] | 0,059 [0,019; 0,102] |
| Hồi quy phân vị (tuyến tính), **có** mức nền | 0,001 [−0,016; 0,014] | −0,016 [−0,044; 0,009] | −0,008 [−0,024; 0,006] |
| LightGBM (cây), **không có** mức nền | 0,116 [0,030; 0,196] | 0,137 [0,037; 0,281] | 0,126 [0,054; 0,205] |
| LightGBM (cây), **có** mức nền | 0,017 [−0,029; 0,052] | −0,032 [−0,064; −0,006] | −0,007 [−0,037; 0,013] |

**Bảng T5b. Hiệu của hai lợi ích** (dương: huấn luyện lại giúp nhiều hơn khi không có mức nền)

| Mô hình | 2018 | 2019 | Gộp |
| --- | ---: | ---: | ---: |
| **Trung bình hai mô hình** | 0,068 [0,016; 0,122] | 0,131 [0,049; 0,244] | 0,100 [0,049; 0,161] |
| Hồi quy phân vị (tuyến tính) | 0,038 [0,003; 0,076] | 0,094 [0,029; 0,176] | 0,066 [0,027; 0,110] |
| LightGBM (cây) | 0,098 [0,016; 0,182] | 0,168 [0,060; 0,321] | 0,133 [0,062; 0,222] |

**Bảng T5c. Pinball của bốn cách** (trung bình hai mô hình)

| Cách | 2018 | 2019 |
| --- | ---: | ---: |
| Không mức nền, không huấn luyện lại | 4,176 | 5,071 |
| Không mức nền, huấn luyện lại 90 ngày | 4,098 | 4,963 |
| Có mức nền, không huấn luyện lại | 3,975 | 4,763 |
| Có mức nền, huấn luyện lại 90 ngày | 3,966 | 4,787 |

Không có mức nền, huấn luyện lại giảm điểm ở cả hai mô hình trong cả hai năm. LightGBM có mức giảm lớn hơn, có thể vì mô hình cây khó dự báo mức cao hơn mức đã thấy. Thí nghiệm chưa kiểm tra cơ chế này. Có mức nền, huấn luyện lại còn làm điểm LightGBM năm 2019 xấu đi trong phép so mô tả.

Thông số được dò cho cách dùng mức nền. Bảng T5c chỉ giúp đọc hiệu của hai lợi ích. Không dùng bảng này để xếp hạng hai cách đặt bài toán.

**Câu có thể dùng.** Trên chuỗi tiểu cầu, lợi ích của huấn luyện lại nhỏ hơn rõ rệt khi có mức nền cập nhật mỗi đêm. Kết luận này áp dụng cho trung bình hai mô hình trong hai năm đã xét.

*Tệp:* `T5/comparisons.csv`, `T5/scores.csv`.

### T6. Nghiên cứu này thấy được khác biệt cỡ nào?

**Câu hỏi.** "Chưa phân biệt được" có nghĩa là không có khác biệt, hay là nghiên cứu quá nhỏ để thấy?

**Bảng T6a. Ngưỡng phát hiện thay đổi pinball với xác suất 80% và mức kém hơn còn chưa bị loại trừ**

| Cặp | Năm | Chênh lệch [95%] | Giảm (túi) | Giảm (%) | Tăng (túi) | Tăng (%) | Mốc 2,8 lần độ lệch chuẩn (túi) | Mức kém chưa loại trừ (%) | p bootstrap | p Diebold–Mariano |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C so với A | 2018 | −0,013 [−0,040; 0,014] | 0,039 | 1,0 | 0,038 | 1,0 | 0,038 | 1,0 | 0,350 | 0,375 |
| B so với A | 2018 | −0,013 [−0,040; 0,014] | 0,039 | 1,0 | 0,038 | 1,0 | 0,038 | 1,0 | 0,350 | 0,375 |
| S2 so với S1 | 2018 | −0,026 [−0,046; −0,002] | 0,033 | 0,8 | 0,031 | 0,8 | 0,032 | 1,2 | 0,022 | 0,025 |
| B so với S2 | 2018 | 0,013 [−0,006; 0,028] | 0,024 | 0,6 | 0,025 | 0,6 | 0,025 | 0,2 | 0,130 | 0,146 |
| C so với A | 2019 | 0,005 [−0,062; 0,132] | 0,143 | 3,0 | 0,135 | 2,8 | 0,139 | 1,3 | 0,916 | 0,925 |
| B so với A | 2019 | 0,016 [−0,064; 0,167] | 0,177 | 3,7 | 0,153 | 3,2 | 0,165 | 1,3 | 0,785 | 0,790 |
| C so với B | 2019 | −0,011 [−0,077; 0,046] | 0,080 | 1,7 | 0,094 | 2,0 | 0,087 | 1,6 | 0,712 | 0,706 |
| S2 so với S1 | 2019 | 0,035 [−0,039; 0,177] | 0,163 | 3,4 | 0,144 | 3,0 | 0,154 | 0,8 | 0,531 | 0,549 |
| B so với S2 | 2019 | −0,018 [−0,042; 0,008] | 0,038 | 0,8 | 0,034 | 0,7 | 0,036 | 0,9 | 0,146 | 0,141 |

Bảng T6a xét nghiên cứu gốc, bắt đầu từ hồi quy phân vị. Mức tăng và giảm tính theo điểm của cách làm mốc. Cột p bootstrap dùng phép lấy mẫu khối cho từng cặp. Bảng T6b tính lại p với 50.000 mẫu cho từng nhóm quyết định.

Các cặp S1 với A (cả hai năm) và C với B (2018) có dự báo trùng nhau nên không có gì để ước lượng.

Năm 2019, mức giảm có thể phát hiện với xác suất 80% là 3,0–3,7% khi so với A và 0,8–1,7% cho C so với B hoặc B so với S2. Năm 2018, ngưỡng phát hiện khi so C với A là 0,99%. Đây là ước lượng sau khi có dữ liệu.

Không dùng ngưỡng phát hiện làm giới hạn của lợi ích. Năm 2019, pinball của A là 4,77697. Chia hai đầu khoảng của C so với A cho điểm này cho thấy C có thể kém tới 1,30% hoặc tốt hơn tới 2,77% trong khoảng 95%.

Kiểm định Diebold–Mariano dùng độ trễ 13 ngày và hiệu chỉnh cho dự báo trước một ngày. Kiểm định giả định chênh lệch ổn định theo thời gian. Đổi mô hình giữa năm có thể làm giả định này sai.

**Bảng T6b. Hiệu chỉnh cho việc so nhiều lần** (Holm và Benjamini–Hochberg, theo từng họ quyết định cũ)

| Họ | Phương án | So với | Chênh lệch | p | p Holm | p Benjamini–Hochberg |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Bộ biến, 2018 | Hồi quy Ridge | hai biến đầu | 0,0163 | 0,749 | 1,000 | 0,799 |
| Bộ biến, 2018 | Hồi quy Lasso | hai biến đầu | 0,0101 | 0,799 | 1,000 | 0,799 |
| Bộ biến, 2018 | Hồi quy Elastic Net | hai biến đầu | 0,0483 | 0,238 | 0,857 | 0,334 |
| Bộ biến, 2018 | Hồi quy phân vị | hai biến đầu | 0,0397 | 0,214 | 0,857 | 0,334 |
| Bộ biến, 2018 | Cây tăng cường theo biểu đồ tần số | hai biến đầu | 0,0651 | 0,088 | 0,598 | 0,306 |
| Bộ biến, 2018 | LightGBM | hai biến đầu | 0,0468 | 0,085 | 0,598 | 0,306 |
| Bộ biến, 2018 | XGBoost | hai biến đầu | 0,0425 | 0,131 | 0,655 | 0,306 |
| Nhịp, 2018 | 90 | 1 | 0,0072 | 0,293 | 0,644 | 0,366 |
| Nhịp, 2018 | 90 | 3 | 0,0095 | 0,161 | 0,644 | 0,299 |
| Nhịp, 2018 | 90 | 7 | 0,0091 | 0,179 | 0,644 | 0,299 |
| Nhịp, 2018 | 90 | 30 | 0,0112 | 0,026 | 0,129 | 0,129 |
| Nhịp, 2018 | 90 | không | 0,0009 | 0,911 | 0,911 | 0,911 |
| Cảnh báo, chạy thử 14 ngày | 4 | không | −0,0086 | 0,559 | 1,000 | 0,699 |
| Cảnh báo, chạy thử 14 ngày | 5 | không | −0,0192 | 0,051 | 0,231 | 0,128 |
| Cảnh báo, chạy thử 14 ngày | 6 | không | −0,0024 | 0,839 | 1,000 | 0,839 |
| Cảnh báo, chạy thử 14 ngày | 7 | không | 0,0421 | 0,046 | 0,231 | 0,128 |
| Cảnh báo, chạy thử 14 ngày | 8 | không | 0,0060 | 0,304 | 0,912 | 0,506 |
| Cảnh báo, chạy thử 28 ngày | 4 | không | 0,0254 | 0,224 | 0,897 | 0,387 |
| Cảnh báo, chạy thử 28 ngày | 5 | không | −0,0057 | 0,636 | 0,897 | 0,636 |
| Cảnh báo, chạy thử 28 ngày | 6 | không | 0,0248 | 0,232 | 0,897 | 0,387 |
| Cảnh báo, chạy thử 28 ngày | 7 | không | 0,0401 | 0,057 | 0,285 | 0,285 |
| Cảnh báo, chạy thử 28 ngày | 8 | không | 0,0053 | 0,358 | 0,897 | 0,447 |
| Cách vận hành, 2018 | C | A | −0,0127 | 0,354 | 1,000 | 0,531 |
| Cách vận hành, 2018 | B | A | −0,0127 | 0,354 | 1,000 | 0,531 |
| Cách vận hành, 2018 | C | B | 0,0000 | 1,000 | 1,000 | 1,000 |
| Cách vận hành, 2018 | S1 | A | 0,0000 | 1,000 | 1,000 | 1,000 |
| Cách vận hành, 2018 | S2 | S1 | −0,0261 | 0,026 | 0,154 | 0,154 |
| Cách vận hành, 2018 | B | S2 | 0,0134 | 0,126 | 0,632 | 0,379 |
| Cách vận hành, 2019 | C | A | 0,0052 | 0,916 | 1,000 | 1,000 |
| Cách vận hành, 2019 | B | A | 0,0165 | 0,779 | 1,000 | 1,000 |
| Cách vận hành, 2019 | C | B | −0,0113 | 0,710 | 1,000 | 1,000 |
| Cách vận hành, 2019 | S1 | A | 0,0000 | 1,000 | 1,000 | 1,000 |
| Cách vận hành, 2019 | S2 | S1 | 0,0349 | 0,523 | 1,000 | 1,000 |
| Cách vận hành, 2019 | B | S2 | −0,0184 | 0,146 | 0,877 | 0,877 |

Không phép nào trong 34 phép tính lại còn rõ sau hiệu chỉnh theo từng nhóm. Thiếu điểm từng ngày cho 59 phép khác nên không thể kết luận về chúng.

**Bảng T6c. Mức cảnh báo 7 của 2018, có và không có đợt tháng 4, chưa hiệu chỉnh** (C so với B, trung bình bảy mô hình)

| Chạy thử | Đợt tháng 4/2018 | Số lần đổi | Chênh lệch [95%] | Kết luận |
| --- | --- | ---: | ---: | --- |
| 28 ngày | giữ | 4 | 0,040 [0,006; 0,088] | có lợi rõ |
| 28 ngày | bỏ | 0 | 0,000 [0,000; 0,000] | không có khác biệt nào xảy ra |
| 14 ngày | giữ | 4 | 0,042 [0,008; 0,090] | có lợi rõ |
| 14 ngày | bỏ | 0 | 0,000 [0,000; 0,000] | không có khác biệt nào xảy ra |

**Cách đọc.** Toàn bộ lợi ích đo được của cảnh báo năm 2018 đến từ một đợt. Bỏ đợt đó thì không còn lần đổi nào và chênh lệch bằng 0. Khi giữ đợt đó, khoảng riêng không chứa 0 nhưng phép so chưa đủ bằng chứng sau hiệu chỉnh ở bảng T6b.

**Bảng T6d. Tập tin cậy mô hình ở mức 90%**

Nhóm so bảy mô hình của B sau chỉnh khoảng. Phương pháp Hansen và cộng sự lần lượt loại mô hình có bằng chứng kém hơn. Thống kê chính T_R xét các cặp. Thống kê bổ sung T_max xét từng mô hình so với trung bình.

| Năm | Thống kê | Số giữ lại | Mô hình bị loại |
| ---: | --- | ---: | --- |
| 2018 | T_R | 7 | Không có |
| 2018 | T_max | 7 | Không có |
| 2019 | T_R | 6 | XGBoost |
| 2019 | T_max | 6 | Hồi quy Elastic Net |

Năm 2018, cả hai cách giữ toàn bộ mô hình. Năm 2019, hai cách loại hai mô hình khác nhau. Kết quả chưa xác định một mô hình duy nhất nên dùng.

*Tệp:* `t6_pairs.csv`, `t6_previous.csv`, `t6_events.csv`, `t6_switches.csv`, `t6_mcs_2018.csv`, `t6_mcs_2019.csv`.

### T7. Nếu lỗi dữ liệu hiếm, hệ thống còn giúp được gì?

Nhóm đưa từng loại lỗi vào ngày 15 của từng tháng, 12 lần mỗi loại mỗi năm. Giả sử tác động cộng dồn, số thao tác bằng số thao tác khi không lỗi cộng số lỗi nhân với số thao tác thêm cho mỗi lỗi. Hai bảng đầu dùng lỗi thiếu một ngày.

**Bảng T7a. Thao tác của người mỗi năm** (số liệu 2019)

| Cách | Năm không có lỗi | Thêm cho mỗi lỗi |
| --- | ---: | ---: |
| A, xem lại mỗi tháng | 13 | 1,8 |
| A, xem lại mỗi tuần | 53 | 2,0 |
| A, xem lại mỗi ngày | 366 | 2,0 |
| S1, B, C | 2 | 3,0 |

**Bảng T7b. Số lỗi mỗi năm mà thao tác của C bằng của A** (dưới mức này C ít việc hơn)

| A xem lại | 2018 | 2019 |
| --- | ---: | ---: |
| mỗi tháng | 10,29 | 9,43 |
| mỗi tuần | 53,00 | 51,00 |
| mỗi ngày | 365,00 | 364,00 |

**Bảng T7c. Mỗi lỗi, C tránh được bao nhiêu so với A xem lại mỗi tuần?**

| Loại lỗi | Túi lệch, 2018 | Túi lệch, 2019 | Dự báo sai, 2018 | Dự báo sai, 2019 |
| --- | ---: | ---: | ---: | ---: |
| Thiếu một ngày | 12 | 16 | 3,8 | 4,0 |
| Ghi trùng một ngày | 20 | 37 | 2,8 | 3,0 |
| Số âm | 78 | 96 | 3,8 | 4,0 |
| Gõ thừa một số 0 | 353 | 434 | −15,6 | 4,0 |
| Ghi 0 thay ô trống | 40 | 50 | 3,8 | 4,0 |

‘Túi lệch’ là tổng độ lệch so với dự báo khi không có lỗi. Với lỗi gõ thừa số 0 năm 2018, C giảm tổng độ lệch nhưng lại làm tăng số dự báo bị ảnh hưởng. Cùng phép so với A, S1 tránh được 3,5 dự báo sai mỗi lỗi.

**Câu có thể dùng.** Trong kịch bản không lỗi năm 2019, C bớt 51 thao tác so với A kiểm tra hằng tuần. Với lỗi thiếu ngày, hai cách cần số thao tác bằng nhau ở 51 lỗi mỗi năm. Khi hệ thống ngừng, không có điểm cắt trong kịch bản kiểm tra hằng tuần. Tệp kết quả tách riêng trường hợp này và có cả phép tính bỏ tháng 12.

S1, B và C kiểm tra và chặn năm loại lỗi dữ liệu theo cùng quy tắc. Lợi ích chặn lỗi thuộc bước kiểm tra dữ liệu. Tác động lên dự báo sau khi lỗi lọt qua có thể khác nhau. Theo người làm khóa luận, lỗi rất hiếm vì sổ được đối chiếu chặt. Đây là lời kể, chưa có số đếm. Chưa thể đổi số thao tác thành thời gian hay tiền.

*Tệp:* `t7_scenarios.csv`.

### T8. Lỗi trong phần mềm được bắt ở đâu?

> **Chưa có kết quả.**

### T9. Khoảng dự báo đáng tin đến đâu?

**Bảng T9a. Cả năm** (mục tiêu: 10%, 50%, 90% số ngày không vượt từng phân vị; 80% số ngày nằm trong khoảng)

| Năm | Cách | Trong khoảng | ≤ phân vị 10% | ≤ trung vị | ≤ phân vị 90% | Chuỗi ngày vượt cận trên dài nhất | Chuỗi ngày ngoài khoảng dài nhất |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2018 | A | 76,7% | 9,3% | 51,5% | 86,0% | 2 | 5 |
| 2018 | S2 | 79,7% | 7,9% | 51,5% | 87,7% | 2 | 5 |
| 2018 | B | 80,3% | 7,7% | 51,0% | 87,9% | 3 | 5 |
| 2018 | C | 80,3% | 7,7% | 51,0% | 87,9% | 3 | 5 |
| 2019 | A | 72,3% | 12,9% | 50,5% | 85,2% | 4 | 5 |
| 2019 | S2 | 79,7% | 9,6% | 50,5% | 89,3% | 4 | 5 |
| 2019 | B | 80,8% | 8,5% | 50,3% | 89,3% | 3 | 5 |
| 2019 | C | 79,7% | 9,6% | 50,0% | 89,3% | 3 | 5 |

**Bảng T9b. Độ phủ theo quý, theo thứ và theo mức nhu cầu dự báo**

| Nhóm ngày | 2018 A | 2018 C | 2019 A | 2019 S2 | 2019 C |
| --- | ---: | ---: | ---: | ---: | ---: |
| Quý 1 | 77% | 80% | 62% | 80% | 80% |
| Quý 2 | 78% | 78% | 77% | 82% | 85% |
| Quý 3 | 77% | 84% | 82% | 80% | 82% |
| Quý 4 | 75% | 79% | 68% | 76% | 73% |
| Thứ Hai | 89% | 91% | 90% | 92% | 90% |
| Thứ Ba | 79% | 81% | 62% | 74% | 75% |
| Thứ Tư | 81% | 83% | 75% | 83% | 81% |
| Thứ Năm | 71% | 75% | 73% | 81% | 79% |
| Thứ Sáu | 75% | 75% | 71% | 76% | 78% |
| Thứ Bảy | 71% | 79% | 75% | 77% | 81% |
| Chủ Nhật | 71% | 79% | 60% | 75% | 73% |
| Dự báo thấp | 79% | 84% | 75% | 81% | 80% |
| Dự báo vừa | 76% | 80% | 74% | 80% | 83% |
| Dự báo cao | 75% | 77% | 68% | 78% | 76% |

Ba nhóm thấp, vừa và cao chia đều theo trung vị dự báo của A trong từng năm. Mọi cách dùng cùng ngày trong mỗi nhóm. Ngày thiếu ngắt chuỗi.

**Câu có thể dùng.** Năm 2019, chỉ thêm bước chỉnh khoảng trên dữ liệu đúng đã đưa độ phủ từ 72,3% ở A lên 79,7% ở S2. Trong quý đầu năm, độ phủ của A là 61,8%, của C là 79,8%. Độ phủ cả năm gần mục tiêu vẫn có thể che khuất chênh lệch giữa các ngày trong tuần.

*Tệp:* `t9_calibration.csv`.

### T10. Hồng cầu tại bệnh viện

Nhóm chấm pinball trên khoảng người dùng thấy và tính khoảng tin cậy theo cùng quy tắc lấy mẫu khối như với tiểu cầu. Phần này chỉ nêu kết luận bằng lời.

| Thay đổi | Pinball | Độ phủ |
| --- | --- | --- |
| Thêm chỉnh khoảng hằng đêm sau kiểm tra dữ liệu | Tốt hơn rõ | Tốt hơn rõ |
| Thêm huấn luyện lại định kỳ sau chỉnh khoảng | Tốt hơn rõ | Chưa đủ bằng chứng |
| Thêm cảnh báo, so mô hình và chạy thử | Không có khác biệt nào xảy ra | Không có khác biệt nào xảy ra |
| Toàn bộ C so với chỉ kiểm tra dữ liệu | Tốt hơn rõ | Tốt hơn rõ |

Với khối ngắn hơn, chưa đủ bằng chứng về lợi ích của chỉnh khoảng đối với pinball. Khi đó, bằng chứng về việc giảm sai số tuyệt đối trung bình cũng yếu đi ở bước huấn luyện lại và ở toàn bộ quy trình. Với khối dài hơn, kết luận về huấn luyện lại giữ nguyên.

Không có lần đổi mô hình nào nên cơ chế cảnh báo và thay mô hình chưa được kiểm nghiệm trên chuỗi này.

**Câu có thể dùng.** Trên chuỗi hồng cầu này, huấn luyện lại định kỳ giúp giảm pinball rõ ngay cả khi đã chỉnh khoảng. Trên chuỗi tiểu cầu có mức nền tự cập nhật, chưa đo được lợi ích tăng thêm rõ ràng. Vì vậy cần theo dõi hiệu quả huấn luyện lại trên từng chuỗi.

**Không được viết.** “C phù hợp nhất với mọi bệnh viện” hoặc “Cảnh báo đã cải thiện dự báo hồng cầu”. Nghiên cứu chưa kiểm tra nguyên nhân khác biệt giữa các chuỗi.

Các lượt chạy hằng đêm bắt đầu trước khi khóa giao thức. Phép so tuân theo quy tắc đã khóa. Kết luận chỉ áp dụng cho chuỗi ở bệnh viện này. Số liệu được tính từ dữ liệu riêng của bệnh viện và không công bố. Vì vậy người đọc không thể tự kiểm tra kết quả.

### T11. Phát hiện và phản ứng nhanh hơn có giúp dự báo tiểu cầu không?

C chỉ đếm ngày vượt cận trên. Trong khi ứng viên đang chạy thử, cảnh báo có thể mở lại nhưng không bắt đầu phép so mới. Bản nhạy hơn cho phép so lại sau 7 ngày. Bản huấn luyện ngay giữ nguyên loại mô hình. Hai lần học do cảnh báo phải cách nhau ít nhất 28 ngày.

**Bảng T11a. Chênh lệch với B, trừ dòng cuối** (trung bình bảy mô hình)

| Cách | 2018 | 2019 |
| --- | ---: | ---: |
| Nhạy, 4/28 ngày, so trên 14 ngày, chạy thử 7 ngày | 0,028 [−0,018; 0,076] | 0,031 [−0,043; 0,073] |
| Cảnh báo thì huấn luyện lại ngay | 0,003 [−0,006; 0,012] | −0,002 [−0,007; 0,006] |
| Biết trước tương lai (mức trần) | 0,184 [0,123; 0,264] | 0,204 [0,119; 0,297] |
| Nhạy so với C đang dùng | −0,012 [−0,090; 0,053] | 0,042 [−0,025; 0,081] |

Nếu biết trước mô hình tốt nhất của từng khối 28 ngày, mức giảm so với B là 4,6% năm 2018 và 4,3% năm 2019. Mức trần này chỉ áp dụng cho các khối cố định. Không thể biết trước kết quả khi vận hành.

**Bảng T11b. Độ trễ từ đầu đợt tăng đến cảnh báo mới trong 56 ngày**

| Bắt đầu | Tăng (túi/ngày) | Số mô hình có cảnh báo | Trễ trung vị (ngày) | Ngắn nhất | Dài nhất | Thay đổi nền (túi) | Tỷ lệ so với mức tăng | Thay đổi phần nới (túi) | Phần nới cuối kỳ (túi) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2018-01-05 | 15,0 | 2 | 24 | 24 | 24 | 2,4 | 16% | 2,0 | −0,6 |
| 2018-03-15 | 29,0 | 4 | 27 | 27 | 28 | 5,4 | 19% | 1,7 | 2,3 |
| 2018-05-16 | 9,0 | 0 | – | – | – | 8,7 | 97% | 0,5 | 2,4 |
| 2018-11-30 | 19,8 | 7 | 21 | 21 | 21 | 5,4 | 27% | 3,0 | 3,9 |
| 2019-03-03 | 25,8 | 0 | – | – | – | −1,7 | −7% | −3,6 | 10,3 |
| 2019-06-11 | 9,8 | 0 | – | – | – | −1,7 | −17% | −1,6 | −0,6 |
| 2019-08-13 | 13,2 | 4 | 10 | 6 | 10 | 6,0 | 45% | 0,7 | 1,8 |
| 2019-11-19 | 26,7 | 6 | 2 | 2 | 8 | 11,2 | 42% | 2,2 | 8,7 |

Mức tăng là nhu cầu trung bình trong 28 ngày kể từ đầu đợt trừ đi trung bình 28 ngày trước đó. Mức nền và phần điều chỉnh cận trên của B được so giữa ngày đầu và ngày thứ 28. Phần nới âm nghĩa là cận trên được hạ xuống.

**Câu có thể dùng.** Không mô hình nào mở cảnh báo mới trong 3/8 đợt tăng. Có 33 lần huấn luyện do cảnh báo trên cả hai năm và bảy lần chạy. Chưa thấy lợi ích rõ của việc huấn luyện ngay hoặc phản ứng nhạy hơn.

*Tệp:* `T11/comparisons.csv`, `T11/delays.csv`, `T11/delays_by_rise.csv`, `T11/hindsight.csv`, `T11/refits.csv`.

### T12. Việc chọn biến dự báo tiểu cầu có phụ thuộc quá nhiều vào năm chọn không?

**Có, nếu muốn xác định một bộ biến ổn định.** Bộ biến phụ thuộc mạnh vào năm chọn. Khi lấy mẫu lại năm 2017, tỷ lệ chọn đúng bộ đang dùng chỉ từ 8,5% đến 34,2% tùy mô hình. Tuy vậy, chưa thấy chọn lại khi vận hành giúp giảm sai số một cách nhất quán.

**T12.1. Chuyển bộ biến giữa các năm.** Hai biến ban đầu là nhu cầu ngày trước và trung bình bảy ngày trước, mỗi biến đều trừ mức nền hiện tại. Mỗi bước thêm nhóm làm pinball giảm nhiều nhất. Dừng khi không còn nhóm nào làm giảm điểm. Nhóm tính đủ 64 tổ hợp cho mỗi mô hình, học lại mỗi 30 ngày với thông số ban đầu.

| Bộ biến | Pinball 2017 | Pinball 2018 | Pinball 2019 |
| --- | ---: | ---: | ---: |
| Chỉ hai biến đầu | 3,7815 | 4,0061 | 4,8973 |
| Chọn trên 2017 | 3,7198 | 3,9770 | 4,8316 |
| Chọn trên 2018 | 3,7467 | 3,9421 | 4,8009 |
| Chọn trên 2019 | 3,7402 | 3,9511 | 4,7823 |
| Bộ đang dùng | 3,7202 | 3,9789 | 4,8338 |
| Thêm cả sáu nhóm | 3,7427 | 3,9624 | 4,8086 |

Bảng lấy trung bình bảy mô hình. Chấm cùng năm chọn hoặc dùng năm sau để chọn cho năm trước chỉ có ý nghĩa mô tả.

| Mô hình | Đang dùng | Chọn trên 2017 | Chọn trên 2018 | Chọn trên 2019 |
| --- | --- | --- | --- | --- |
| Hồi quy Ridge | thứ, trễ ngắn, thời tiết | thứ, trễ ngắn, thời tiết | lễ | thứ, lễ, trễ ngắn, trễ vừa |
| Hồi quy Lasso | thứ, trễ ngắn, thời tiết | thứ, trễ ngắn, thời tiết | thứ, lễ | thứ, lễ, trễ ngắn, trễ vừa |
| Hồi quy Elastic Net | thứ, trễ ngắn, thời tiết | thứ, trễ ngắn, thời tiết | thứ, lễ, trễ ngắn, trễ vừa, thời tiết | thứ, lễ, trễ ngắn, trễ vừa |
| Hồi quy phân vị | thứ, lễ, quanh lễ, trễ ngắn, thời tiết | thứ, lễ, quanh lễ, trễ ngắn, thời tiết | thứ, lễ | thứ, lễ, quanh lễ, trễ ngắn, trễ vừa |
| Cây tăng cường theo biểu đồ tần số | thứ, lễ, quanh lễ, trễ ngắn, thời tiết | thứ, lễ, trễ ngắn, thời tiết | thứ, lễ, trễ ngắn | thứ, lễ, trễ ngắn, thời tiết |
| LightGBM | thứ, lễ, quanh lễ | thứ, lễ, quanh lễ | thứ, lễ, trễ ngắn | thứ, lễ, trễ ngắn |
| XGBoost | thứ, lễ, quanh lễ, trễ ngắn | thứ, lễ, quanh lễ, trễ ngắn | lễ, quanh lễ, trễ ngắn | lễ, quanh lễ |

‘Thứ’ là ngày trong tuần. ‘Quanh lễ’ là khoảng thời gian trước và sau ngày lễ, mỗi phía hai tuần. Độ trễ ngắn dùng ngày thứ hai và thứ ba trước ngày dự báo. Độ trễ vừa dùng các mốc 7, 14, 28 ngày và trung bình 28 ngày. Thời tiết lấy từ ngày trước.

**Vì sao bộ đang dùng khác bộ chọn lại trên 2017?** Với cây tăng cường theo biểu đồ tần số, nghiên cứu gốc xếp cột theo thứ tự thêm nhóm. Thêm nhóm quanh lễ giảm pinball 0,00203 túi. T12 xếp theo thứ tự trong cấu hình để mỗi tổ hợp chỉ có một thứ tự cột. Cùng nhóm đó làm tăng pinball 0,00289 túi. Học lại riêng hai cặp với cùng dữ liệu và thông số xác nhận chỉ đổi thứ tự cột đã đủ đảo chiều. T12.6 giữ thứ tự gốc cho bộ đang dùng.

**T12.2. Bộ chọn trên 2017 so với hai biến đầu, chấm năm 2019**

| Mô hình | Chênh lệch [95%] |
| --- | ---: |
| Hồi quy Ridge | 0,0613 [−0,0373; 0,1657] |
| Hồi quy Lasso | 0,0464 [−0,0202; 0,1208] |
| Hồi quy Elastic Net | 0,0525 [−0,0367; 0,1458] |
| Hồi quy phân vị | 0,0526 [−0,0171; 0,1426] |
| Cây tăng cường theo biểu đồ tần số | 0,1565 [0,0476; 0,2828] |
| LightGBM | 0,0792 [−0,0004; 0,1898] |
| XGBoost | 0,0118 [−0,0372; 0,0601] |
| ★ Trung bình bảy mô hình | 0,066 [0,008; 0,129] |

Sau Holm, p = 0,16960. Chưa đủ bằng chứng về lợi ích trung bình. Khi dùng thông số đã dò, chênh lệch với hai biến đầu là 0,06880 [0,00819; 0,13683] cho bộ chọn lại trên 2017 và 0,06862 [0,00820; 0,13671] cho bộ đang dùng. Đây là các đối chiếu mô tả, không thuộc sáu phép chính.

**T12.3. Độ ổn định khi chọn lại trên 1.000 mẫu khối của năm 2017**

| Mô hình | Thứ | Lễ | Quanh lễ | Trễ ngắn | Trễ vừa | Thời tiết | Đúng bộ đang dùng |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hồi quy Ridge | 79,5% | 50,0% | 29,4% | 64,0% | 5,8% | 71,1% | 26,2% |
| Hồi quy Lasso | 78,6% | 46,9% | 36,3% | 76,6% | 11,8% | 77,8% | 25,1% |
| Hồi quy Elastic Net | 81,0% | 49,6% | 31,3% | 69,6% | 4,3% | 75,0% | 26,5% |
| Hồi quy phân vị | 76,3% | 71,5% | 68,0% | 57,5% | 49,0% | 86,3% | 8,5% |
| Cây tăng cường theo biểu đồ tần số | 89,3% | 81,3% | 50,8% | 54,6% | 9,0% | 68,2% | 8,8% |
| LightGBM | 74,9% | 77,1% | 59,3% | 34,8% | 14,1% | 51,0% | 13,6% |
| XGBoost | 64,3% | 98,5% | 54,7% | 59,2% | 7,6% | 44,4% | 34,2% |

Các cột nhóm biến ghi tỷ lệ mẫu có chọn nhóm đó. Cột cuối đòi hỏi toàn bộ lựa chọn trùng với bộ đang dùng. Khi chuyển từ 2017 sang 2018, 7/7 mô hình đổi bộ. Từ 2017 sang 2019, con số này là 6/7.

**T12.4–T12.5. Các đối chiếu mô tả trên 2019**

| So sánh | Chênh lệch [95%] |
| --- | ---: |
| Cả sáu nhóm so với hai biến đầu | 0,089 [0,016; 0,181] |
| Tốt nhất khi biết trước 2019 so với bộ đang dùng | 0,051 [0,013; 0,112] |
| Chọn từng nhóm trên 2019 so với bộ đang dùng | 0,051 [0,013; 0,112] |
| Chọn trên 2018 so với chọn trên 2017 | 0,031 [−0,015; 0,095] |

Đối chiếu riêng toàn bộ dự báo lưu cho 64 tổ hợp xác nhận quy tắc thêm từng nhóm tìm đúng bộ duy nhất có điểm thấp nhất năm 2019 ở cả 7 mô hình. Vì thế hai dòng giữa trùng nhau. Cả hai đều dùng kết quả tương lai. Không thể coi phần chênh lệch này là lợi ích sẽ thu được khi vận hành. Chuyển năm chọn từ 2017 sang 2018 chưa có lợi rõ.

*Tệp:* `T12/transfer.csv`, `T12/selection.csv`, `T12/stability.csv`, `T12/comparisons.csv`, `T12/tuned.csv` và `../1_predictor_trials.csv`.

#### T12.6. Có nên chọn lại biến khi vận hành?

Dùng thông số vận hành và nhịp 90 ngày. **C + lịch** chọn lại cho bảy mô hình mỗi lần học lại sau lần đầu, trên 365 ngày có điểm ngay trước đó. **C + cảnh báo** chỉ chọn lại khi mở phép so. Nhóm chọn biến trên 365 ngày có điểm ngay trước cửa sổ so sánh 28 ngày. Hai cửa sổ không trùng nhau. Mô hình đang phục vụ vẫn giữ bộ cũ. Ứng viên phải qua 28 ngày chạy thử.

Chọn biến, so ứng viên và chạy thử dùng điểm trước chỉnh khoảng. Cảnh báo và kết quả dưới đây dùng khoảng người dùng thấy.

| So với C | 2018 | 2019 | Gộp |
| --- | ---: | ---: | ---: |
| C + lịch | −0,04161 [−0,07725; −0,01862] | 0,00162 [−0,02243; 0,03029] | −0,02003 [−0,04161; −0,00252] |
| C + cảnh báo | −0,00475 [−0,03011; 0,01342] | 0,01285 [−0,02798; 0,05608] | 0,00404 [−0,01916; 0,02680] |

| Năm | Cách | Pinball | Sai số tuyệt đối trung bình (túi) | Độ phủ | Độ rộng (túi) |
| ---: | --- | ---: | ---: | ---: | ---: |
| 2018 | C | 3,94553 | 12,215 | 79,6% | 38,611 |
| 2018 | C + cảnh báo | 3,95028 | 12,249 | 79,4% | 38,545 |
| 2018 | C + lịch | 3,98715 | 12,395 | 79,1% | 38,660 |
| 2019 | C | 4,79621 | 14,500 | 79,2% | 45,589 |
| 2019 | C + cảnh báo | 4,78336 | 14,502 | 78,6% | 45,335 |
| 2019 | C + lịch | 4,79460 | 14,544 | 79,2% | 45,615 |

**Chi phí cho một lần chạy theo từng mô hình khởi đầu**

| Năm | Bắt đầu từ | Cách | Lượt chọn | Bộ đổi | Quay lại bộ cũ | Lần học thêm | Lần đổi khi phục vụ |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2018 | Hồi quy Ridge | C + cảnh báo | 2 | 13 | 1 | 1390 | 1 |
| 2018 | Hồi quy Ridge | C + lịch | 4 | 24 | 2 | 2650 | 0 |
| 2018 | Hồi quy Lasso | C + cảnh báo | 1 | 6 | 0 | 680 | 0 |
| 2018 | Hồi quy Lasso | C + lịch | 4 | 24 | 2 | 2650 | 0 |
| 2018 | Hồi quy Elastic Net | C + cảnh báo | 2 | 13 | 1 | 1390 | 1 |
| 2018 | Hồi quy Elastic Net | C + lịch | 4 | 24 | 2 | 2650 | 1 |
| 2018 | Hồi quy phân vị | C + cảnh báo | 1 | 6 | 0 | 680 | 0 |
| 2018 | Hồi quy phân vị | C + lịch | 4 | 24 | 2 | 2650 | 0 |
| 2018 | Cây tăng cường theo biểu đồ tần số | C + cảnh báo | 2 | 11 | 0 | 1370 | 0 |
| 2018 | Cây tăng cường theo biểu đồ tần số | C + lịch | 4 | 24 | 2 | 2650 | 0 |
| 2018 | LightGBM | C + cảnh báo | 2 | 13 | 1 | 1390 | 1 |
| 2018 | LightGBM | C + lịch | 4 | 24 | 2 | 2650 | 1 |
| 2018 | XGBoost | C + cảnh báo | 3 | 18 | 2 | 2080 | 1 |
| 2018 | XGBoost | C + lịch | 4 | 24 | 2 | 2650 | 1 |
| 2019 | Hồi quy Ridge | C + cảnh báo | 3 | 13 | 0 | 2090 | 1 |
| 2019 | Hồi quy Ridge | C + lịch | 4 | 21 | 0 | 2795 | 1 |
| 2019 | Hồi quy Lasso | C + cảnh báo | 2 | 10 | 0 | 1425 | 1 |
| 2019 | Hồi quy Lasso | C + lịch | 4 | 21 | 0 | 2795 | 0 |
| 2019 | Hồi quy Elastic Net | C + cảnh báo | 4 | 20 | 2 | 2820 | 2 |
| 2019 | Hồi quy Elastic Net | C + lịch | 4 | 21 | 0 | 2795 | 1 |
| 2019 | Hồi quy phân vị | C + cảnh báo | 3 | 14 | 0 | 2105 | 1 |
| 2019 | Hồi quy phân vị | C + lịch | 4 | 21 | 0 | 2795 | 0 |
| 2019 | Cây tăng cường theo biểu đồ tần số | C + cảnh báo | 1 | 7 | 0 | 670 | 1 |
| 2019 | Cây tăng cường theo biểu đồ tần số | C + lịch | 4 | 21 | 0 | 2795 | 1 |
| 2019 | LightGBM | C + cảnh báo | 4 | 20 | 2 | 2820 | 2 |
| 2019 | LightGBM | C + lịch | 4 | 21 | 0 | 2795 | 1 |
| 2019 | XGBoost | C + cảnh báo | 4 | 20 | 2 | 2820 | 2 |
| 2019 | XGBoost | C + lịch | 4 | 21 | 0 | 2795 | 0 |

Mỗi lượt chọn xét cả bảy mô hình. Cột bộ đổi đếm các bộ khác lượt trước, kể cả ứng viên chưa phục vụ. Quay lại là một phần trong số đó. Số lần học thêm là ước tính khi không dùng lại dự báo đã tính. Các dòng là những lần chạy thay thế nhau.

**Quyết định theo giao thức.** Chỉ bản theo cảnh báo được xét để thêm ở trạng thái tắt. Điểm trung bình không được cao hơn C ở bất kỳ năm nào và phải thấp hơn C ở ít nhất một năm, sau khi bỏ qua sai số làm tròn. Năm 2018 điểm cao hơn C, dù khoảng riêng chứa 0. Năm 2019 điểm thấp hơn C. Điều kiện khuyên bật cũng không đạt vì hai năm trái dấu và đầu dưới khoảng gộp âm.

**Không thêm chức năng chọn lại biến theo cảnh báo, kể cả ở trạng thái tắt. Không khuyến nghị bật.** Bản theo lịch kém C rõ trong phép so mô tả gộp hai năm. Xét riêng thì năm 2018 kém rõ, còn năm 2019 chưa phân biệt được.

*Tệp:* `T12/operational.csv`, `T12/operational_gains.csv`, `T12/result.yaml`.

### O1. Nhật ký vận hành trên Amazon Web Services (AWS)

> **Chưa có kết quả.**

### O2. Diễn tập phục hồi trên bản sao

> **Chưa có kết quả.**

### O3. Tái lập và truy vết bởi tác nhân phần mềm

> **Chưa có kết quả.**

## 4. Trả lời ngắn cho hội đồng

| Nếu hội đồng hỏi | Trả lời | Mục |
| --- | --- | --- |
| Chọn lần lượt có bỏ sót thiết lập tốt hơn? | Ô đứng đầu năm 2018 chưa cho thấy lợi ích rõ trong năm sau. | T1 |
| Nhóm có đủ dữ liệu để kết luận không có khác biệt? | Không. Năm 2019, mức giảm có thể phát hiện với xác suất 80% là 3,0–3,7% khi so với A và 0,8–1,7% cho C so với B hoặc B so với S2. | T6 |
| Nhóm đã hiệu chỉnh khi so nhiều lần chưa? | Có. Chỉ tác động của mức nền lên lợi ích huấn luyện lại còn rõ sau Holm trong sáu phép chính. | ★ |
| Bằng chứng cho mức cảnh báo đang dùng có bền không? | Bỏ đợt tháng 4/2018 thì không còn lần đổi nào trong năm đó. Năm sau chưa thấy lợi ích rõ. | T3, T6 |
| Có thể lấy trung bình đều các mô hình? | Chưa phân biệt được cách này với C bắt đầu từ hồi quy phân vị. Phải chạy đủ bảy mô hình mỗi đêm. | T3 |
| Vì sao cần đo lại hiệu quả huấn luyện lại? | Trên tiểu cầu có mức nền tự cập nhật, lợi ích tăng thêm chưa rõ. Trên hồng cầu tại bệnh viện, pinball giảm rõ. Chưa biết nguyên nhân khác biệt. | T4, T5, T10 |
| Nếu không có lỗi thì còn lợi ích gì? | Năm 2019 trên tiểu cầu, C bớt 51 thao tác so với kiểm tra tay hằng tuần. | T7 |
| Cảnh báo sớm hơn có giúp không? | Chưa thấy lợi ích rõ trên chuỗi tiểu cầu. | T11 |
| Bộ biến có ổn định không? | Bộ biến phụ thuộc mạnh vào năm chọn. Khi lấy mẫu lại năm 2017, tỷ lệ chọn đúng bộ đang dùng chỉ từ 8,5% đến 34,2% tùy mô hình. Không thêm chức năng chọn lại biến theo cảnh báo, kể cả ở trạng thái tắt. Không khuyến nghị bật. | T12 |
| Đã đo khả năng bắt lỗi phần mềm và phục hồi chưa? | Đang thử lỗi phần mềm. Chưa có kết luận về nơi phát hiện lỗi. Chưa có báo cáo hoàn chỉnh về thời gian phục hồi. | T8, O2 |

## 5. Hạn chế phải nêu cùng kết quả

- Các phép ★ xét chuỗi tiểu cầu công khai. Nhóm đã xem cả hai năm. Trước khi viết T5, nhóm đã thấy dự báo của mô hình cây thay đổi nhiều hơn mô hình tuyến tính khi huấn luyện lại trên năm 2018.
- Khoảng tin cậy theo ngày phụ thuộc vào những đợt đổi đã xảy ra. Số đợt ít nên khoảng có thể quá hẹp. Thử nghiệm trước trong giao thức cho độ bao phủ khoảng 92–94% với khối 14 ngày. Mức ý nghĩa 5% chỉ gần đúng.
- Bảy mô hình là một tập cố định. Bản phát lại không thực thi cổng chặn huấn luyện lại. T3 và T4 đếm riêng các lần cổng sẽ chặn.
- T12 dùng cả các đối chiếu biết trước kết quả. Không dùng chúng để dự báo lợi ích khi vận hành. Sự khác nhau về thứ tự cột cũng ảnh hưởng việc chọn biến.
- Với hồng cầu, các lượt chạy bắt đầu trước khi khóa giao thức. Phép so theo quy tắc đã khóa chỉ xét chuỗi ở bệnh viện này. Người đọc không thể kiểm tra số liệu riêng.
- T8 và O2 chưa có kết quả hoàn chỉnh. Chưa thể suy ra khả năng bắt lỗi phần mềm hay thời gian phục hồi thực tế.

## 6. Đưa vào khóa luận ở đâu?

| Nội dung | Vị trí đề xuất |
| --- | --- |
| Sáu phép ★, sức phát hiện và tập tin cậy mô hình (T6) | Chương 5, trước các so sánh chi tiết |
| Lưới thiết lập (T1), mức nền trên tiểu cầu (T5), độ ổn định bộ biến (T12) | Chương 5, phần kiểm tra độ bền |
| Thành phần của C, cách lấy trung bình, tuổi mô hình, thao tác, độ phủ và phản ứng nhanh (T2–T4, T7, T9, T11) | Chương 6, phần vận hành |
| Đối chiếu bằng lời với hồng cầu tại bệnh viện | Phần thảo luận và hạn chế |
| Lỗi phần mềm, diễn tập và tái lập (T8, O2, O3) | Phần vận hành khi có kết quả |

## 7. Chạy lại

Để dựng lại tài liệu từ các bảng công khai đã lưu, chạy `python tools/write_robustness_results.py` ở thư mục gốc. Phần T10 chỉ chứa lời kết luận đã được phép công bố.

Để chạy lại các phép tính công khai, cần dữ liệu Zenodo, các dự báo và bằng chứng của nghiên cứu gốc. Chạy phần tập tin cậy mô hình và đối chiếu biến đã dò thông số trên máy giữ dự báo của T3 và T12.

```bash
python tools/run_robustness_study.py --stage all --workers 5 --references ~/thesis-runs
python tools/robustness_statistics.py
python tools/robustness_statistics.py --stage mcs
python tools/check_robustness_predictors.py
python tools/write_robustness_results.py
```

Các bảng nằm trong [thư mục kết quả](../reports/thesis_study/robustness/). Tệp `result.yaml` của từng bước phát lại ghi phiên bản mã, giao thức, dữ liệu và lệnh chạy. Tệp `result_statistics.yaml` ghi lệnh tạo các bảng thống kê.
