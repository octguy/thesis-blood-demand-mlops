# Mỗi lựa chọn: vì sao dùng, và khi nào không nên dùng

Viết ngày 01/01/2027. Bảng này gồm cả những lựa chọn không phải con số, như cách chấm điểm hay cách cập nhật mô hình. Từng con số trong cấu hình có ở [`decisions.yaml`](../configs/public/decisions.yaml).

Cột **Mức** nói thật bằng chứng đến đâu:

| Mức | Nghĩa là |
|---|---|
| **Hơn rõ** | Tốt hơn các cách đã so, khoảng tin cậy 95% không chứa 0 |
| **An toàn** | Không phải lúc nào cũng tốt nhất, nhưng không thua nhiều ở tình huống nào đã thử |
| **Ngang** | Chưa phân biệt được với cách khác, nên chọn cách rẻ hoặc đơn giản hơn |
| **Thua** | Có cách khác tốt hơn. Giữ vì lý do khác, và lý do đó được ghi ra |
| **Quy ước** | Chọn theo thói quen trong ngành hoặc vì tiện. Không có phép so |

Mọi phép so dùng pinball, thấp hơn là tốt hơn. Cột cuối dẫn tới lệnh trong [bảng thí nghiệm](../experiments/README.md#mọi-thí-nghiệm-của-đề-tài), nơi ghi lệnh nào đã chạy lại và có trùng không.

## Dự báo

| Lựa chọn | Đã so với | Tốt khi | Không tốt khi | Mức | Chạy lại |
|---|---|---|---|---|---|
| **Dự báo mức lệch khỏi baseline 90 ngày**, không dự báo thẳng nhu cầu | Không có baseline; 28, 180, 365 ngày | Mức nhu cầu thay đổi | Nhu cầu đứng yên: không có baseline tốt hơn 1,9%. Sụt mạnh: 28 ngày tốt hơn 2,9% | An toàn | tốt nhất, khi nào |
| **Mô hình ban đầu: hồi quy phân vị** | Sáu mô hình kia và trung bình 7 ngày, năm 2018 | Cần cả mức thấp, giữa và cao | Hơn mô hình thứ hai (Lasso) chỉ 0,7%. Nếu chỉ xét mức cao thì Lasso tốt hơn | Ngang với Lasso, hơn trung bình 7 ngày 7% | `run_thesis_study` |
| **Giữ bảy mô hình để thay nhau** | Lấy trung bình cả bảy | Một mô hình nổi trội, như 2018 (3,918 so với 3,957) | Không mô hình nào nổi trội, như 2019 (4,772 so với 4,725) | Ngang. Giữ bảy mô hình để thử được việc thay mô hình | độ bền T3 |
| **Bảy mô hình nhỏ** | LSTM, Chronos | Ít dữ liệu: LSTM kém C 0,37 túi năm 2019 | Chronos thấp hơn C 0,05 túi năm 2019, chưa rõ | Hơn LSTM, ngang Chronos | mô hình ngoài hệ thống |
| **Feature nhu cầu hôm trước** | Bỏ đi | Luôn có ích trên tiểu cầu: bỏ đi thì kém 3,6% | Chưa thấy | Hơn rõ | căn cứ |
| **Các feature khác** (2 và 3 ngày trước, thứ, lễ, thời tiết) | Bộ ban đầu | Chọn từ năm 2017 | Trên 2018 chưa phân biệt được với bộ ban đầu | Ngang | `run_thesis_study` |
| **Ba mức 0,1, 0,5 và 0,9**, tức khoảng 80% | 50%, 90%, 95% | Không mức nào sát mục tiêu hơn rõ | Phụ thuộc bệnh viện sợ thiếu hay sợ thừa | Quy ước. **Phải hỏi bệnh viện** | căn cứ |
| **Chỉnh khoảng theo 56 ngày gần nhất** | Không chỉnh; 28, 112 ngày | Nhu cầu đổi hoặc dao động mạnh: hơn không chỉnh 3,0–3,5% | Nhu cầu ổn định: không chỉnh hơn 0,4% | An toàn | tốt nhất, khi nào |
| **Nới hai cận cùng một lượng** | Chỉnh riêng từng cận | Tiểu cầu | Xe buýt và tàu sau 2020: chỉnh riêng tốt hơn 4,1% và 5,3% | Ngang trên tiểu cầu, thua khi nhu cầu đổi mạnh | tốt nhất, khi nào |

## Cập nhật mô hình

| Lựa chọn | Đã so với | Tốt khi | Không tốt khi | Mức | Chạy lại |
|---|---|---|---|---|---|
| **Học từ tất cả dữ liệu** (expanding window) | 90, 180, 365, 730 ngày gần nhất | Nhịp tuần giữ nguyên: trên tiểu cầu hơn 180 ngày 0,31 túi, rõ | Cách nhu cầu lặp lại đã đổi hẳn: xe buýt và tàu sau 2020 kém 22% và 48% | Hơn rõ 90 và 180 ngày trên tiểu cầu. Hơn 365 ngày nhưng chưa rõ sau hiệu chỉnh Holm | cửa sổ học; tốt nhất, khi nào |
| **Học lại từ đầu**, không tinh chỉnh | Học thêm 10 cây trên dữ liệu mới (LightGBM) | Học lại chỉ mất vài giây | Mô hình lớn, học lại tốn nhiều giờ | Ngang. Chọn học lại vì bản mới không mang theo lỗi của bản cũ và ai cũng tạo lại được | cửa sổ học; tinh chỉnh |
| **Retrain mỗi 90 ngày** | Không bao giờ; 28, 180 ngày; và 1, 3, 7, 30 ngày trên 2018 | Baseline đã theo kịp mức nhu cầu mỗi đêm | Nhịp tuần đổi hoặc sụt mạnh: 28 ngày hơn 0,3–0,4% | An toàn, gần như không khác 28 ngày | tốt nhất, khi nào |
| **Chỉ so lại bảy mô hình khi 7 trong 28 ngày vượt cận trên** | Không bao giờ; mức 5, 9; tính cả hai phía; cứ 28 ngày so một lần | Muốn ít lần thay mô hình: khoảng 0,6 lần mỗi năm thay vì 4 lần | Chỉ quan tâm sai số: so theo lịch tốt hơn ở cả bảy tình huống, nhiều nhất 1,25% | **Thua** so theo lịch. Trên tiểu cầu chưa thấy khác biệt | tốt nhất, khi nào |
| **Chỉ nhìn phía vượt cận trên** | Nhìn cả hai phía | Thiếu máu nguy hiểm hơn thừa máu | Nhu cầu sụt: hai phía tốt hơn 0,3% | Ngang về sai số. Chọn theo mục đích | tốt nhất, khi nào |
| **Chạy song song 28 ngày trước khi thay** | 0, 7, 14, 21, 42 ngày | Chặn mô hình hỏng: số lọt qua giảm 49 điểm phần trăm. Quyết định đúng 69%, không chạy song song thì 56% | Cần thay gấp: phải chờ 28 ngày. 42 ngày còn đúng hơn (74%) | Hơn rõ so với không chạy. Ngang 21 ngày | ngưỡng |
| **Chặn bản học lại lệch quá 2,6 túi** | Không chặn; hai cách chặn khác | Mô hình hoặc dữ liệu hỏng: chặn 84% và 80% | Chặn nhầm 2 trong 301 lần học bình thường | Hơn rõ | rà soát phương pháp |

## Dữ liệu và con người

| Lựa chọn | Đã so với | Tốt khi | Không tốt khi | Mức | Chạy lại |
|---|---|---|---|---|---|
| **Hỏi lại khi số cao hơn 5 lần baseline** | 1,5, 2, 3 lần | Gõ thừa một số 0: bắt 1.031 trong 1.068 ngày, không báo nhầm ngày nào | Gõ nhầm trong khoảng bình thường thì không thấy | Hơn rõ | căn cứ |
| **Hỏi lại khi số thấp hơn 1/5 baseline** | 1/2 đến 1/10 | Gõ thiếu một chữ số: bắt 1.064 trong 1.068 ngày, hỏi thừa 6 ngày | Nhu cầu thật sự rất thấp: vẫn phải trả lời một câu hỏi thừa | Có căn cứ: không mức nào tốt hơn ở cả hai mặt | tốt nhất, khi nào |
| **Dừng và hỏi người** khi thiếu số | Tự điền rồi chạy tiếp | Số có thể được sửa trong tối đó | Không có ai trả lời: đêm đó không có dự báo mới | Quy ước. Chưa thử với người thật | — |
| **Điền ngày thiếu bằng số của 7 ngày trước**, khi người trả lời là không biết | Số hôm trước; trung vị bốn ngày cùng thứ | Nhịp tuần rõ | Không mức nào hơn rõ | Ngang | điền ngày thiếu |

## Cách đánh giá

| Lựa chọn | Đã so với | Tốt khi | Không tốt khi | Mức |
|---|---|---|---|---|
| **Pinball** | MAE | Cần chấm cả mức dự phòng | MAE dễ giải thích hơn, nên khóa luận báo kèm | Quy ước |
| **Khối 14 ngày khi lấy mẫu lại** | 1, 7, 28 ngày, độ dài tự động | Các ngày gần nhau giống nhau | 2 trong 22 quyết định đổi khi dùng độ dài tự động | Quy ước, đã thử độ nhạy |
| **Holm, mức 95%** | 99%, Benjamini–Hochberg | So nhiều cặp cùng lúc | Ở 99%, lợi ích của cảnh báo không còn rõ | Quy ước, đã thử độ nhạy |
| **Dự báo lần lượt từng ngày, chỉ dùng dữ liệu trước đó** | — | Giống lúc chạy thật | — | Bắt buộc, không phải lựa chọn |

## Công cụ

Không có thí nghiệm nào chọn các công cụ này, và khóa luận không nên viết như thể có.

| Công cụ | Dùng để | Cách khác |
|---|---|---|
| MLflow | Ghi mỗi lần học, tham số và phiên bản mô hình | Weights & Biases, hoặc chỉ ghi tệp |
| DVC | Gắn mỗi dự báo với đúng bản dữ liệu đã dùng | Lưu bản sao theo ngày |
| Prefect ở máy cá nhân, EventBridge trên AWS | Chạy mỗi đêm và thử lại khi lỗi | cron đủ dùng cho một bệnh viện |
| PostgreSQL | Giữ dự báo, quyết định và câu trả lời của người | SQLite, đang dùng khi phát lại trên máy cá nhân |
| Streamlit, Grafana | Trang cho nhân viên và bảng theo dõi cho kỹ sư | Một báo cáo mỗi sáng |
| AWS | Chạy mỗi đêm mà không cần máy của nhóm | Máy chủ trong bệnh viện. Với dữ liệu thật, cách này có thể hợp hơn vì dữ liệu không ra ngoài |

Một người với một máy tính có thể làm phần dự báo bằng cron và vài tệp. Các công cụ trên đáng dùng khi cần biết *mô hình nào, học từ dữ liệu nào, đã cho ra con số này*.

## Điều chưa chứng minh được

1. **Cảnh báo không phải cách tốt nhất** để quyết định khi nào so lại mô hình.
2. **Học từ tất cả dữ liệu có thể sai nặng** khi quy luật đổi hẳn. Hệ thống không tự nhận ra lúc nào nên quên.
3. **Mức C không tốt hơn rõ** các mức đơn giản hơn trên tiểu cầu.
4. Khoảng 80% có hợp với bệnh viện không: chưa hỏi.
5. "Dừng và hỏi người" chưa được thử với nhân viên thật.
6. Mọi chuỗi đều đã được xem trước. Chưa có phép thử nào trên dữ liệu hoàn toàn mới.
7. Thông số và feature của bảy mô hình chỉ được chọn với baseline 90 ngày và toàn bộ dữ liệu.

## Phần người khác chưa chạy lại được

- **Khôi phục từ bản sao lưu**: cần gói lịch sử chưa công bố.
- **T1–T7, T9, T11, T12**: nhóm đã chạy lại và ra trùng, nhưng người ngoài cần tag `robustness-protocol-locked`, hiện chưa có trên GitHub.
- **T8, O2, O3** (cài lỗi vào phần mềm, diễn tập phục hồi, agent làm theo hướng dẫn): làm tay, không có lệnh chạy lại. Chỉ xem được bản ghi.
- **Xe buýt và tàu**: trang dữ liệu của Chicago từ chối cả hai máy ở Việt Nam mà nhóm đã thử. Cần nơi tải khác.
- **Hồng cầu (T10)**: số liệu của bệnh viện, không công bố.
