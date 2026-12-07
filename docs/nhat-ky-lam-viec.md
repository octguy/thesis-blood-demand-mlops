# Nhật ký làm việc

> Ghi lại **đã làm gì, phát hiện gì, sửa gì và vì sao**, để sau này đọc lại vẫn hiểu.
> Mới nhất ở trên cùng. Mỗi mục ghi kèm commit liên quan (xem chi tiết bằng `git show <mã commit>`).
> Claude cập nhật file này sau mỗi lần làm việc.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở `docs/notes/` và `docs/meetings/` không nhắc lại.

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Certificate / Completion report | | Giấy chứng nhận / bảng điểm chi tiết từng học phần của khóa CITI |
| Claude Artifact | | Trang web riêng tư trên claude.ai do Claude tạo, dùng để lưu bộ slide; mở bằng link, tải về được PowerPoint/PDF |
| Commit message | | Dòng mô tả đi kèm mỗi commit, cho biết commit đó thay đổi gì |
| Conventional Commits | | Quy ước viết commit message dạng `loại(phạm vi): mô tả`, ví dụ `docs(notes): add guide` |
| Findings | | Tên file ghi chú khảo sát bệnh viện cục bộ (không commit lên repo) |
| Force push | | Ghi đè lịch sử commit trên GitHub bằng lịch sử ở máy mình. Nguy hiểm nếu người khác đã lấy code về |
| Private / Public repo | | Repo riêng tư (chỉ người được mời mới xem được) / công khai (ai cũng xem được) |
| Quiz | | Bài kiểm tra nhanh để rà soát lỗ hổng kiến thức |
| Skill | | Bộ hướng dẫn + script đóng gói sẵn để Claude làm một việc lặp lại theo cùng một cách |
| Speaker notes | | Ghi chú lời nói đi kèm từng slide, chỉ người trình bày thấy |
| Timeout | | Trang web không trả lời trong thời gian chờ cho phép nên bị bỏ qua |
| Virtual environment / `.venv` | | Môi trường Python riêng của dự án, cài thư viện vào đây để không ảnh hưởng máy |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| grep | Lệnh tìm một chữ hay một mẫu chữ trong file |
| matplotlib | Thư viện Python để vẽ biểu đồ |

### Đánh giá và metric — Metric cho bài toán dự báo số (đề tài máu)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Rearrangement | | Sắp xếp lại các phân vị dự báo của cùng một ngày cho đúng thứ tự nhỏ → lớn, khi các model phân vị train riêng cho kết quả bị ngược |

---

## 07/12/2026 (Thứ hai)

### Cắt gọn tài liệu lỗi thời và sửa liên kết chéo
- **Làm:**
  - Xóa 4 tài liệu đã hết giá trị hoặc bị thay thế hoàn toàn: `docs/notes/05-huong-dan-xin-quyen-mimic-iv.md` (không còn dùng MIMIC-IV), `docs/notes/09-lo-trinh-hoc-ML-MLOps.md` (lộ trình quiz đầu vào 29/11 chứa số liệu v1/v2 đã rút lại), `docs/notes/18-demo-tieu-cau-zenodo.md` (trùng hoàn toàn với hai báo cáo 06/12 và còn trỏ tới tài liệu 17 đã xóa), và `docs/meetings/2026-12-02-bao-cao-thu-4.md` (dàn ý họp cũ chưa điền ghi chú, dùng công cụ cũ).
  - Cắt gọn [tài liệu 03](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md) (bỏ phần phương án synthetic/MIMIC, kiến trúc cũ Pandera/Evidently/LightGBM và kế hoạch 4 tuần 29/11; giữ khung nghiệp vụ, bảng chế phẩm, tổng quan Malaysia và tài liệu nền); đồng bộ [tài liệu 16](notes/16-he-thong-v4-devops.md) theo code hiện hành (bỏ tham chiếu tài liệu 10 và "lượng đặt", cập nhật 107 test); sửa các liên kết chéo trong `07`, `14`, `15`, hai báo cáo 06/12, [README](../README.md) và các mục nhật ký lịch sử.
  - Dọn sạch lịch sử git: gộp các commit nháp trên nhánh `poc/zenodo-real-data`, xóa nhánh `wip/ets-sarima`, gỡ 2 file PDF bản quyền trong `docs/references/` và các báo cáo/biểu đồ cũ đã rút lại khỏi lịch sử git (giữ 2 file PDF cục bộ, thêm `docs/references/*.pdf` vào `.gitignore`).

## 06/12/2026 (Chủ nhật)

### Dọn dẹp hình ảnh, tài liệu cũ và đồng bộ tài liệu 11, 16, README
- **Làm:** xóa 2 biểu đồ đã rút lại (`zenodo_v2_ordering.png`, `ops_demand_shift_2019.png`), tài liệu cũ `06-danh-sach-du-lieu-can-xin.md` (đã có contract 0.3 trong tài liệu 11) và 4 file `.gitkeep` thừa ở thư mục đã có code; chạy lại `notebooks/02_plot_backtest.py` để cập nhật `zenodo_backtest_2019.png` từ số liệu hiện hành; đồng bộ tài liệu `11`, `16`, `03` và bảng mục lục [README](../README.md) theo code hiện tại.

### Tổng hợp tài liệu kiến thức cốt lõi và dọn các ghi chú cũ đã rút lại
- **Làm:** viết [tài liệu 07](notes/07-kien-thuc-he-thong-va-mlops.md) tổng hợp kiến thức cốt lõi ML + MLOps (bản đồ 3 tầng code, phân vị và pinball loss, hiệu chỉnh khoảng 56 ngày, giám sát 28 ngày / PSI 56 ngày, quality gate / shadow, lưu trọng số trên MLflow và trạng thái trên SQLite, 3 tiêu chí chấm điểm MLOps). Xóa 5 tài liệu lỗi thời / đã rút lại (`07-pipeline-v1.md`, `08-pipeline-v2.md`, `10-van-hanh-v3.md`, `17-nhat-ky-dang-so-cap-phat.md`, `2026-12-06-poc-chung-minh-duoc-gi.md`), cập nhật nhãn sơ đồ trong [báo cáo tổng hợp PoC Zenodo](meetings/2026-12-06-tong-hop-poc-zenodo.md) và sửa các liên kết trong [README](../README.md) cùng tài liệu `03`, `11`, `16`.

### Viết báo cáo tổng hợp PoC trên Zenodo (dữ liệu, pipeline ML + MLOps, giả định)
- **Làm:** viết lại [báo cáo tổng hợp PoC Zenodo](meetings/2026-12-06-tong-hop-poc-zenodo.md) theo bố cục 4 phần cho buổi trình bày giảng viên: (1) khảo sát 7 nguồn dữ liệu công khai và lý do chọn Zenodo, (2) phân tích bộ Zenodo 14651033, (3) kiến trúc và quy trình ML + MLOps minh họa bằng 3 sơ đồ kèm số liệu minh họa, (4) đối chiếu giả định PoC với kết quả khảo sát nghiệp vụ bệnh viện (đã ẩn danh). Cập nhật bảng tài liệu ở [README](../README.md).

### Cải tiến vòng lặp bằng cách cho thời gian chạy qua từng đêm; báo cáo tiến độ lấy Zenodo làm trung tâm
- **Làm** (commit kèm mục này):
  - Thêm bản dev của cấu hình vận hành (`configs/public/ops_zenodo_dev2018.yaml`): giống hệt bản chính, chỉ lùi một năm (train 2016, validation 2017, replay 2018). Mọi thông số mới chọn trên 2018; năm 2019 chạy một lần để kiểm tra.
  - Năm script trong `notebooks/06`–`10`: so khoảng train lại, chọn cách hiệu chỉnh khoảng, đo dao động của năm validation, chạy lại vòng lặp 2018 với các cách đặt ngưỡng, nhìn lại quyết định promote / reject sau 90 ngày.
  - Code: lớp hiệu chỉnh khoảng khi phục vụ (`ops/calibration.py`, CQR cửa sổ trượt, có tùy chọn ACI). Ngưỡng cảnh báo hai mức (WARNING kích hoạt train lại, CRITICAL báo người), ngưỡng CRITICAL đo từ năm validation lúc bootstrap. API, dashboard, Prometheus hiển thị khoảng đã hiệu chỉnh.
  - Viết lại [báo cáo tiến độ 06/12](meetings/2026-12-06-bao-cao-tien-do-poc.md): Zenodo làm trung tâm, hệ thống MLOps xây quanh nó, số liệu hiện hành, mục 5 về các cải tiến.
- **Phát hiện:**
  - Năm 2018, vòng lặp tốt hơn giữ nguyên model đầu năm 4,7% (pinball 4,21 so với 4,42); năm 2019 thì bằng nhau. Lợi ích của train lại thay đổi theo năm.
  - Ngưỡng 1,5× / 0,15 nằm trong dao động bình thường (năm validation 2017 vượt 31 và 46 ngày), nhưng các lần train lại do nó kích hoạt lại làm model tốt hơn năm 2018 (4,21 so với 4,27–4,38 với ngưỡng cao hơn).
  - Hiệu chỉnh khoảng: năm 2018 giảm pinball 4,21 → 4,11, độ phủ 67% → 80%. **Năm 2019 (test) kém 0,7%** (4,81 → 4,84): khoảng gốc năm 2019 đã gần đúng 80%, và khởi động bằng sai số năm validation làm khoảng tháng 1–2 quá rộng (độ phủ 92%). Từ tháng 3, độ phủ 79,6%, điểm ngang khoảng gốc.
  - Nhìn lại 90 ngày sau: quyết định của shadow khớp 4/5 lần (2018), 3/4 lần (2019; một lần chỉ còn 12 ngày để so). Bằng chứng yếu (đoán ngẫu nhiên đạt từ 7/9 với xác suất ~9%), nhưng cho thấy shadow có vẻ có ích. Năm 2019 ba ứng viên qua gate đều bị shadow loại, shadow đúng 2/3: **sửa nhận định** ở mục 06/12 bên dưới, chỗ đáng nghi là cửa sổ gate 28 ngày, không phải cả gate lẫn shadow.
  - Nguồn gốc số liệu: replay dev và test chạy bằng code đã commit ở `682cc50` / `b43d414` (`summary.json` ghi `ec71f52-dirty` vì lúc chạy code chưa commit; không sửa `src/` sau khi các lần chạy bắt đầu). Dòng `hand` trong `threshold_variants.csv` lấy từ lần chạy dev đầu tiên, trước khi có cảnh báo hai mức (13 cảnh báo nghiêm trọng); `summary.json` của dev hiện là lần chạy lại với cấu hình cuối (cùng lịch sử model, 4 cảnh báo nghiêm trọng).
  - Dự báo luôn thấp hơn thực tế khi nhu cầu tăng đều (2,9–5,5 đơn vị/ngày tùy cách train lại).
  - Khi nhiều tiến trình gradient boosting chạy cùng lúc trên máy 4 nhân, mỗi tiến trình mở 4 luồng nên chậm hàng chục lần. Chạy với `OMP_NUM_THREADS=1` cho kết quả giống hệt (đã kiểm tra), nhanh hơn nhiều.
- **Sửa và vì sao:** lịch train lại giữ 90 ngày (30/90/180 chênh dưới 0,4% trên 2018). Ngưỡng kích hoạt giữ 1,5× / 0,15 (tốt nhất trên 2018), thêm mức CRITICAL để không báo động giả cho người. Bật hiệu chỉnh khoảng (tốt nhất trên 2018), dù trên 2019 không giúp. Chi tiết lý do ghi trong cấu hình.
- **Chưa chắc chắn:** chỉ có một năm dev. Cách khởi động lớp hiệu chỉnh chưa thử phương án khác (thử trên 2019 rồi chọn là chọn theo năm test). Giãn cách 14 ngày và dung sai gate 5% vẫn chưa có căn cứ. Dòng cuối phần ghi chú buổi họp của báo cáo tiến độ nói về cách bệnh viện mua máu: cần nhóm quyết định có giữ trong file commit không.

### Viết báo cáo PoC chứng minh được gì
- **Làm:** viết lại báo cáo tiến độ PoC tập trung vào 6 nguyên lý MLOps đã kiểm chứng qua PoC (bài học rút ra + quyết định đi kèm), lấy số liệu làm minh họa và giảm nhẹ phần chi tiết công cụ hạ tầng, bỏ các câu hỏi giả định (nay đã gộp vào tài liệu 07).
- **Chưa chắc chắn:** trạng thái chạy thực tế của CI/CD trên GitHub Actions chưa xác minh vì chưa push.

### Chốt demo là dự báo tiểu cầu Zenodo; khóa luận là hệ thống MLOps
- **Làm** (`ec71f52`, `572473c`): nhóm chọn cách trình bày: khóa luận là hệ thống MLOps dự báo nhu cầu máu, còn demo dùng tiểu cầu Zenodo làm trường hợp công khai. Lý do và giới hạn ghi ở tài liệu 18 (`notes/18-demo-tieu-cau-zenodo.md`, đã xóa).
  - Cấu hình vận hành có thêm khối `display` (tên chuỗi, đơn vị, nguồn dữ liệu), chỉ dùng để hiển thị. Dashboard đọc khối này qua API: tiêu đề "tiểu cầu (tổng cấp cứu + thường)", ngay dưới là dòng ghi nguồn Zenodo, Nam Ninh, 2016–2019, không phải dữ liệu của bệnh viện trong khóa luận.
  - Bỏ bảng tên chế phẩm mô phỏng (huyết tương, tủa lạnh, tiểu cầu gạn tách...) khỏi dashboard.
  - Mẫu cấu hình cho sổ bệnh viện có khối `display` riêng (ví dụ "hồng cầu", "túi"); kiểm tra profile cho phép khối này khác bản công khai.
- **Phát hiện:** dataset và bài báo gốc không ghi D1/D2 đếm theo túi hay đơn vị điều trị (tài liệu 13), nhưng dashboard, Grafana và cách chấm đều ghi "túi". Kiểm tra dashboard bằng chạy thật (không có trình duyệt trên máy chủ, nên dựng trang bằng bộ test của Streamlit trên 46 đêm đầu năm 2019): không lỗi, tiêu đề, dòng nguồn và đơn vị hiển thị đúng.
- **Sửa và vì sao:** đổi thành "đơn vị" cho Zenodo, vì ghi "túi" là khẳng định điều dữ liệu không nói. Sổ bệnh viện thì khai đơn vị trong cấu hình. Không khai thì mặc định "đơn vị", không mặc định "túi".
- **Chưa chắc chắn:** giảng viên hướng dẫn có chấp nhận cách trình bày này không (đánh giá hệ thống trên dữ liệu công khai, nghiệp vụ bệnh viện tách thành chương riêng).

### Bỏ dữ liệu mô phỏng và cách chấm theo chi phí; hệ thống chỉ chạy trên dữ liệu thật của Zenodo
- **Làm** (`31ef7ab`, `e4387ad`, `d38dc8f`; báo cáo chạy lại `2d40eee`):
  - Xóa bộ sinh nhật ký mô phỏng, nguồn `simulated_log`, các cấu hình và báo cáo dạng sổ. Test của data contract dùng vài dòng viết tay thay cho nhật ký sinh ngẫu nhiên.
  - Xóa công thức chi phí của bài báo gốc (thiếu cấp cứu / thiếu thường / dư), critical ratio, việc chọn phân vị trên năm validation, cấu hình v1/v2/v3 và báo cáo của chúng.
  - Xóa kịch bản "nhu cầu ×1,4 từ 01/07". Replay chỉ so vòng lặp với chính nó khi không bao giờ train lại, trên cùng các ngày thật.
  - Vòng lặp mỗi đêm giờ dự báo **nhu cầu**, không phải lượng đặt hàng: trung vị (dự báo chính) và khoảng dự báo 80% (phân vị 0,1 và 0,9) của tổng tiểu cầu Zenodo. API, dashboard, Grafana đổi theo.
  - Ngày được điền (01/03/2019, không có trong file gốc) không còn được dùng làm nhãn khi train. Trước đây nó vẫn được train như số thật.
  - Sửa quality gate: chỉ chấm trên ngày champion chưa thấy lúc train.
  - Mỗi thông số của cấu hình vận hành (`configs/public/ops_zenodo_daily.yaml`) ghi lý do, hoặc ghi rõ "CHƯA CÓ CĂN CỨ".
- **Phát hiện:**
  - Dữ liệu thật duy nhất có trong pipeline lúc này là Zenodo: 3 chuỗi tiểu cầu theo ngày (cấp cứu, thường, tổng) và thời tiết, 2016–2019. Đường đọc file Zenodo đã là "dữ liệu gốc + chuyển đổi tối thiểu": dựng lại ngày (file không có cột ngày, cột thứ bị đặt tên lệch), đổi tên cột. Không cần thêm lớp mô phỏng nào.
  - Backtest năm 2019 trên tổng tiểu cầu (chạy lại bằng code mới): ETS sai 18,0% số túi (WAPE), gradient boosting 18,1%, trung vị gradient boosting 17,8%, trung bình 7 ngày 19,3%. Các baseline không đổi so với lần chạy trước (chúng không train nên không bị ảnh hưởng bởi việc bỏ ngày được điền).
  - **Khoảng dự báo 80% quá hẹp:** chỉ chứa số thật ở 68% số ngày năm 2019 (gradient boosting), 76% (trung bình 7 ngày + phân vị sai số). Năm validation 2018 cũng chỉ 64%.
  - Chuỗi cấp cứu năm 2019: 47% số ngày là 0 túi, trung vị 1 túi, cao nhất 8 túi. Model trung vị dự báo 0 túi mọi ngày (WAPE = 1,0), nên dự báo điểm theo ngày gần như không dùng được cho chuỗi này.
  - **Replay vòng lặp mỗi đêm trên 363 ngày năm 2019** (`reports/ops-public-zenodo/`):
    - Vòng lặp giữ model đầu năm (train trên 2016–2018) suốt 353/363 ngày, nên so "có train lại" với "không bao giờ train lại" trong replay gần như là so một model với chính nó: pinball 4,81 túi/ngày ở cả hai, MAE của trung vị 14,59 so với 14,62 túi, độ phủ 81% so với 81%. Phép so này một mình không nói được train lại có ích hay không.
    - Phép so độc lập: backtest train lại **mỗi 30 ngày** với dữ liệu mới nhất, chấm trên đúng 363 ngày đó, có pinball **4,92**, MAE 14,75, độ phủ 68%, đều kém hơn một chút so với model đầu năm (4,81 / 14,59 / 81%). Kém nhất ở phân vị 0,9 (4,30 so với 4,08): model train lại cho cận trên thấp hơn. Vậy trên chuỗi này, năm 2019, train lại thường xuyên không cải thiện dự báo; việc vòng lặp ít khi thay model là hợp với dữ liệu, không phải bằng chứng là quy tắc đã sai.
    - Model chỉ được thay một lần (20/12, khi model mới thắng 14 ngày shadow). Ba lần khác (03/02, 04/05, 02/08) ứng viên qua quality gate (28 ngày trước đó) nhưng thua champion trong 14 ngày shadow ngay sau; một lần (31/10) trượt gate. Phỏng đoán từ 3 trường hợp, chưa kiểm định: với hai model gần như ngang nhau, cửa sổ 28 và 14 ngày có thể quá ngắn để phân biệt, nên kết quả gate và shadow phần lớn là ngẫu nhiên.
    - Cảnh báo: 2 lần sai số cao (02/02, 05/12), 11 lần PSI báo phân bố nhu cầu đổi (5 mức nghiêm trọng). Không lần cảnh báo PSI nào kéo theo việc train lại, vì chỉ quy tắc sai số cao được cấu hình để kích hoạt train lại.
    - Độ phủ khoảng 80% trong replay là 81%, cao hơn backtest (68%), vì khoảng trong replay rộng hơn: trung bình 45,0 túi so với 34,2 túi. Khác nhau rõ nhất từ tháng 5 đến tháng 11. Replay dùng gần như suốt năm một model train trên 2016–2018; backtest train lại mỗi 30 ngày với dữ liệu mới nhất. Chưa kiểm tra vì sao model train lại có khoảng hẹp hơn.
    - Độ phủ trên năm validation 2018 chỉ 64%, nên quy tắc độ phủ lấy mốc 64% chứ không phải 80% danh nghĩa: chỉ cảnh báo khi độ phủ 28 ngày gần nhất dưới 49% (64% − 0,15).
  - Quality gate cũ có lỗi: ngay sau một lần promote, 28 ngày gần nhất có thể nằm trong dữ liệu train của champion, nên champion được chấm trên dữ liệu đã học còn ứng viên thì không. Test mới tái hiện được lỗi (14 ngày thay vì 6).
- **Sửa và vì sao:**
  - Dữ liệu mô phỏng: các chuỗi hồng cầu, huyết tương chỉ là tổng tiểu cầu nhân tỷ lệ tự đặt cộng nhiễu, nên kết quả trên đó không nói gì về chế phẩm thật. Kết quả mô phỏng ở mục 06/12 bên dưới và tài liệu 17 coi như **rút lại**.
  - Cách chấm: hệ số chi phí của bài báo do tác giả tự đặt, không đo được. Thay bằng **pinball loss trung bình trên 3 phân vị** (đơn vị túi): chấm cả trung vị lẫn khoảng dự báo, và là proper scoring rule (model chỉ được điểm tốt nhất khi báo đúng phân vị thật). Độ phủ của khoảng dự báo giám sát riêng.
  - Khoảng 80% thay vì 95%: 3 năm train chỉ có khoảng 27 ngày ở mỗi đuôi 2,5%, quá ít để ước lượng; mỗi đuôi 10% có khoảng 109 ngày.
  - Ba model phân vị train riêng có thể cho phân vị bị ngược (cận dưới > trung vị). Mỗi dòng được sắp xếp lại (rearrangement), cách này không làm sai số tăng.
- **Chưa chắc chắn:**
  - Các ngưỡng 1,5× điểm tham chiếu, giảm độ phủ 0,15, train lại mỗi 90 ngày, giãn cách 14 ngày, dung sai gate 5%, shadow 14 ngày đều **chưa có căn cứ**; đã ghi rõ trong cấu hình.
  - Tham số gradient boosting chưa được tune.
  - Chưa hiệu chỉnh khoảng dự báo cho đúng 80%; nếu làm thì chỉnh trên năm validation, không chỉnh theo năm test 2019.
  - Zenodo là tiểu cầu của một bệnh viện ở Trung Quốc, nên kết quả chỉ cho thấy hệ thống MLOps chạy đúng trên dữ liệu thật, không phải lời giải cho bài toán của bệnh viện mình.

### Cả hệ thống chạy trên nhật ký dạng sổ, sẵn sàng chuyển sang sổ thật (kết quả đã rút lại, xem mục trên)
- **Làm** (`b3a005f`, `f0eb5ea`, `207d128`; báo cáo `1a95c40`, `40eb637`): làm tiếp kế hoạch đã duyệt hôm 05/12. Chi tiết cho báo cáo ở tài liệu 17 (`notes/17-nhat-ky-dang-so-cap-phat.md`, đã xóa).
  - Pipeline: thêm **WAPE** (sai bao nhiêu % số túi) và **khoảng dự báo 80%** (coverage, độ rộng, interval score). Hai profile công khai: `configs/public/log_daily.yaml` (nhật ký dạng sổ) và `log_daily_noisy.yaml` (có lỗi chép sổ).
  - Vòng lặp vận hành: chuỗi đặt hàng lấy từ cấu hình (mặc định `RBC_ALL`), cách chấm thay được (`scorer: pinball` mặc định; `liang_cost` cho cấu hình Zenodo cũ). Registry bọc mọi model dựa trên feature thành MLflow pyfunc. API, Grafana, Prometheus, dashboard đổi sang tên chỉ số chung. Docker Compose mặc định chạy cấu hình mới.
  - Chuyển sang sổ thật: mẫu cấu hình `configs/templates/real_*.example.yaml` và lệnh `python -m bloodcast.profiles check` kiểm tra cấu hình thật giống profile công khai (trừ phần dữ liệu) và chỉ ghi vào `data/private_reports/`.
  - Chạy thử chuyển đổi trên dữ liệu giả, theo đúng đường đi của dữ liệu thật: chạy hết, không có file mới nào ngoài `data/private_reports/`.
- **Phát hiện:**
  - Trên nhật ký dạng sổ (tổng mỗi ngày = Zenodo), ETS và gradient boosting sai khoảng **21% số túi** mỗi ngày (`RBC_ALL`, 2019); trung bình 7 ngày 22%.
  - **Khoảng 80% của gradient boosting quá hẹp:** chỉ phủ 66–73% số ngày. Phân vị 0,9 thật ra chỉ phủ 0,80. Cùng hiện tượng "đặt hụt" đã thấy ở v2: phải đo coverage thật.
  - Replay vận hành 2019 trên nhật ký dạng sổ (pinball, phân vị 0,9): khi nhu cầu tăng 40% từ 01/07, tự train lại giảm sai số nửa cuối năm **43%** so với giữ model cũ; model mới dùng thật từ 14/08 (6 tuần). Năm bình thường 4/5 ứng viên trượt gate.
  - **Pinball ở phân vị 0,9 dễ dãi với đặt dư:** năm bình thường champion đặt dư nhiều (tháng 6: đặt 66 túi, dùng 46; đủ hàng 93%), mà ứng viên bám sát hơn vẫn không thắng ở gate. Cùng model trong backtest (train lại mỗi 30 ngày) đủ hàng 80%. Lúc đầu tưởng là lỗi; so từng ngày thì tháng 1 hai bên trùng nhau (69 túi), chỉ lệch từ khi backtest train lại.
  - Chạy lại pipeline v2 và vận hành v3 (Zenodo) bằng code mới: mọi con số đã commit trùng khớp. Không ghi đè báo cáo cũ, để tài liệu 08, 10 khớp với dấu vết commit cũ.
  - Lỗi chép sổ "chép một dòng hai lần" không phát hiện được bằng kiểm tra dữ liệu (hai túi cùng phút là chuyện có thật), chỉ thấy số dòng giống hệt tăng.
- **Sửa và vì sao:**
  - Chi phí của bài báo (thiếu 500, dư 200) không phải chi phí của bệnh viện mình, nên không dùng làm thước đo mặc định nữa; chấm bằng pinball loss tính bằng túi và tỷ lệ ngày đủ hàng.
  - Ô số lượng trống trước đây làm pipeline dừng; nay là "không biết số", tính như ngày thiếu (giới hạn `max_missing_days`), được điền và không chấm điểm. Sổ chép tay chắc chắn có ô không đọc được.
- **Chưa chắc chắn:** ba chuỗi chế phẩm đều là cùng một tổng Zenodo chia theo tỷ lệ tự đặt, nên không nói gì về sự khác nhau giữa chế phẩm thật. Chưa làm góc nhìn theo chu kỳ đặt hàng (cộng dự báo 1 ngày thành chu kỳ cho khoảng dự báo sai). ETS chưa làm champion được trong vòng lặp. Chưa có lịch lễ Việt Nam.

## 05/12/2026 (thứ Bảy)

### Nhật ký cấp phát mô phỏng và contract 0.3 theo hình dạng sổ viết tay
- **Làm** (`73f5835`, `e77e4d4`):
  - Thảo luận cách làm demo chuyển được sang dữ liệu thật. Nhóm chốt: thiết kế cho trường hợp **"không có gì thêm"**. Báo cáo tổng hợp theo tháng ngắn và không được bổ sung, nên không dựa vào; chỉ **sổ cấp phát viết tay** có đủ dữ liệu vận hành nhiều năm. Cột của sổ thật chỉ đặt trong `configs/hospital*.yaml` (git bỏ qua).
  - Sinh nhật ký cấp phát từng lần **neo vào Zenodo**: tổng số túi mỗi ngày là nhu cầu tiểu cầu thật (khớp 100% cả 1.461 ngày), phần chia theo chế phẩm, giờ, cỡ mỗi lần là tự đặt. File có giấy provenance (sha256); nguồn công khai `simulated_log` từ chối file không có giấy này, nên sổ thật không thể đi nhầm đường công khai.
  - Contract 0.3 ([tài liệu 11, mục 2.5](notes/11-hop-dong-du-lieu-benh-vien.md)): nhóm máu và túi trả về thành tùy chọn nhưng phải khai báo; ô còn dấu ditto bị từ chối. Bộ sinh dữ liệu có `--profile book` và `--noise` (ô trống, chép trùng, sai năm, đọc nhầm mã chế phẩm).
- **Phát hiện:** ngày 01/03/2019 thiếu trong Zenodo phải ghi vào giấy provenance là "không chấm điểm", nếu không thì sau khi thành nhật ký nó trông như một ngày thật.
- **Chưa chắc chắn:** sổ thật có cột nhóm máu không; bước chép sổ (OCR hay gõ tay) chưa làm, chờ ảnh trang đầu sổ và sự cho phép của bệnh viện.

## 04/12/2026 (thứ Sáu)

### Hệ thống v4: bản chạy thử MLOps + DevOps trên dữ liệu công khai
- **Làm** (`9fa3780` → `dcb0065`): làm mọi phần không cần dữ liệu bệnh viện, theo kế hoạch đã trình bày với nhóm. Chi tiết ở [tài liệu 16](notes/16-he-thong-v4-devops.md).
  - CI trên GitHub Actions: test, lint, quét secret, và **privacy guard** chặn commit file dữ liệu / model / secret / bảng tính / ảnh. Cùng kiểm tra chạy ở máy trước mỗi commit (`git config core.hooksPath .githooks`).
  - Tách vòng lặp v3 thành `run_day(T)`: mỗi đêm là một lần chạy độc lập, trạng thái lưu trong kho vận hành.
  - Prefect lập lịch (chế độ demo: mỗi 20 giây một "đêm" của năm 2019), Docker Compose 8 dịch vụ, dashboard Streamlit, `/metrics` + Prometheus + Grafana, GitHub Actions build / quét lỗ hổng / đẩy image lên GHCR.
- **Phát hiện:**
  - Chạy lại năm 2019 bằng code mới cho kết quả **trùng khớp hoàn toàn** với v3 ở cả hai kịch bản. Dự báo do container sinh ra cũng trùng (31 đêm đầu).
  - Docker mở cổng xuyên firewall của máy chủ. Một lần thử Streamlit ngoài Docker đã nghe trên IP công khai (chỉ dữ liệu công khai và dữ liệu giả, đã tắt ngay). Nay mọi cổng chỉ mở trên `127.0.0.1`.
  - MLflow mặc định gửi telemetry ra ngoài; đã tắt ở MLflow, Prefect, Streamlit, Grafana.
  - Image đầu tiên có 6 lỗ hổng HIGH trong gói hệ điều hành; thêm bước cập nhật gói thì còn 0.
  - Code sửa trên Windows mang ký tự xuống dòng CRLF; thêm `.gitattributes` để repo luôn lưu LF.
- **Sửa và vì sao:** API trước đây mở kho vận hành ở chế độ ghi và không đóng kết nối; nay mở chỉ đọc theo từng request, để chạy được trên volume chỉ đọc và không rò kết nối khi chạy lâu.
- **Chưa chắc chắn:** CI/CD chưa chạy lần nào vì các commit chưa push. Chưa tự deploy (cần nhóm quyết). Chưa làm phần thí nghiệm: thử model huấn luyện sẵn Chronos cần cài PyTorch (chờ nhóm đồng ý); ảnh hưởng Tết lấy từ Zenodo và thử dự báo theo tháng trên Zenodo / Malaysia gộp tháng thì không bị chặn, làm tiếp.

### Đọc toàn văn thêm 3 bài (Sun 2021, Elmachtoub & Grigas, B3)
- **Làm** (`66883f8`): tìm bản mở của các bài trong [tài liệu 15](notes/15-bai-bao-tien-than-va-lien-quan.md) trước đây chỉ đọc tóm tắt hoặc đọc một phần. Đọc toàn văn Sun 2021 (trang HTML trên PMC; file PDF và phụ lục bị chặn bằng reCAPTCHA nên không tải), Elmachtoub & Grigas và B3 (arXiv). Viết lại mục 3.P3, 4.B3, 4.B5 và các bảng.
- **Phát hiện:**
  - **Sun 2021** là một bệnh viện lớn ở Bắc Kinh. **77% máu dự trù cho mổ không được dùng** (không rõ tính theo đơn hay theo đơn vị). Lượng dự trù gửi trước 1–3 ngày được dùng làm feature, nên đáng hỏi bệnh viện có dữ liệu đơn dự trù không. Bài không nói cách chia train/test, và bài chính không có baseline.
  - **Elmachtoub & Grigas** chỉ áp dụng cho bài toán có hàm mục tiêu tuyến tính, và chỉ thử trên dữ liệu giả lập. Bài toán newsvendor của Zenodo không thuộc dạng này; cách tương ứng là dự báo phân vị.
  - **B3:** chính sách (s, S) đơn giản cũng giảm thiếu và hủy rất nhiều so với thực tế ở bệnh viện Hamilton; ADP chỉ hơn vài phần trăm chi phí, có trường hợp thua (theo bảng 4 của bài; một phần chênh lệch với thực tế có thể do chính mô phỏng). Nên dùng (s, S) làm baseline khi mô phỏng tồn kho.
- **Chưa chắc chắn:** Fanoodi 2019 là bài đóng, không có bản mở, cần nhóm tự lấy. Chưa đọc phụ lục của Sun.

### Đọc toàn văn bài Liang 2026 (bài gốc Zenodo, bản AAM)
- **Làm** (`e8f7c86`): nhóm tải được bản AAM (lưu ở `data/external/papers/`, không commit, có mã SHA-256). Đọc toàn văn, thêm [tài liệu 15](notes/15-bai-bao-tien-than-va-lien-quan.md) mục 2.1 (dữ liệu, model, cách đánh giá, bảng kết quả, chỗ bài và gói code khác nhau). Sửa các chỗ liên quan ở tài liệu 13, 14 và 15.
- **Phát hiện:**
  - **Nguồn dữ liệu:** nhu cầu tiểu cầu của **một bệnh viện ở Nam Ninh** (tây nam Trung Quốc), lấy từ hồ sơ trung tâm máu khu vực Nam Ninh, 2016–2019, có cho phép chính thức. Tóm tắt bài lại ghi "một trung tâm máu khu vực", nên bài tự mâu thuẫn.
  - **Bài ghi chia train/test theo thời gian 80/20**, nhưng các file trong gói Zenodo chia ngẫu nhiên 70/30 (đã đối chiếu từng dòng ở tài liệu 13). Model trong bài có phần cung bị hụt (θ), còn gói code không có. Vì vậy số trong bài không tái lập được từ gói Zenodo.
  - Bài tự mâu thuẫn thêm một chỗ: mục 5.1 gọi cả 4 cách "truyền thống" là không dùng feature, nhưng LR, LLR thật ra hồi quy theo năm, tháng, thời tiết. Lần sửa đầu (`e8f7c86`) chép theo mục 5.1, đã sửa lại.
  - Chi phí trong bài là 10 / 5 / 2 nhân dân tệ (theo ý kiến người quản lý bệnh viện), cùng tỷ lệ với 1000 / 500 / 200 trong code.
  - "Giảm chi phí tới 53,25%" là so với cách tệ nhất (MD). So với SAA (không dùng feature) chỉ giảm khoảng 5% (1 năm) đến 19% (4 năm). Model thắng đổi qua từng bảng (RF, KR, RF, DNN) với chênh lệch nhỏ, mỗi bảng chỉ một lần chia, nên có thể là nhiễu.
- **Sửa và vì sao:**
  - Bỏ gợi ý "Thành Đô / Bệnh viện Tây Hoa" (mục dưới), vì bài ghi rõ Nam Ninh.
  - Tài liệu 13 trước ghi "trung tâm máu, không phải bệnh viện như tài liệu 03" và dùng "cuối tuần không giảm" làm bằng chứng. Nay đã biết đây là một bệnh viện, nên tài liệu 03 gọi là bệnh viện là đúng, còn lập luận cuối tuần thì sai. Các chỗ chê "chia ngẫu nhiên" nay ghi rõ là lỗi của **gói code**, không phải của cách bài mô tả.
- **Chưa chắc chắn:** vì sao bệnh viện này cuối tuần không giảm (có thể số liệu là lượng giao / đặt ghi ở trung tâm máu, không phải lượng truyền); θ trong thí nghiệm lấy từ đâu; các fold cross-validation có xáo trộn ngày không; vì sao gói code khác bài. Chưa có phụ lục điện tử (EC) của bài.

### Đọc 4 bài đóng (Luo & Chen 2020, 2021; Abolghasemi 2023; Mirjalili 2022)
- **Làm:** nhóm lấy được PDF 4 bài (lưu ở `data/external/papers/`, không commit, có mã SHA-256). Đọc toàn văn, cập nhật tài liệu 15 (mục 0, 3.P4–P6, 4.B10, bảng tổng hợp) và thêm ghi chú nguồn dữ liệu vào tài liệu 13.
- **Phát hiện:**
  - **Gợi ý nguồn dữ liệu Zenodo:** bài Luo & Chen 2021 (cùng nhóm tác giả bài Liang) dùng dữ liệu thật về lượng tiểu cầu **Trung tâm Máu Thành Đô giao cho Bệnh viện Tây Hoa**, 2010–2017, khoảng 30–60 đơn vị/ngày năm 2014–2016. Zenodo 2016 trung bình 57,9/ngày, và tên `D1`/`D2` (cấp cứu / thường) lấy từ bài Luo & Chen 2020. Nếu đúng thì Zenodo là **lượng giao từ trung tâm máu cho một bệnh viện**, không phải lượng truyền.
  - **Scoping review chép sai số của Mirjalili 2022:** trộn số của hai bệnh viện. Số đúng: HGH hủy 8,67% → 2,54%, thiếu 13,86% → 4,01%.
  - Mirjalili 2022 coi túi giao ngoài 8h–16h là đơn khẩn cấp, và cờ "trước/sau ngày lễ" là feature mạnh ở bệnh viện nhỏ. Code mẫu công khai trên GitHub.
  - Abolghasemi 2023 không dự báo nhu cầu: ML học bắt chước lời giải tối ưu trên dữ liệu mô phỏng; dùng được ý "zero-inflated negative binomial cho ngày bằng 0" và "đổi hàm loss làm đổi quyết định".
- **Sửa:** tài liệu 15 trước ghi Luo & Chen "không dùng dữ liệu thật" (theo tóm tắt); bài 2021 thật ra có dùng dữ liệu thật để chọn phân phối.
- **Đính chính (cùng ngày, sau khi đọc bài Liang):** gợi ý nguồn Zenodo ở trên **sai**; bài Liang ghi dữ liệu của một bệnh viện ở Nam Ninh (mục trên).
- **Chưa chắc chắn:** nguồn Zenodo chỉ là suy luận. Có một điểm phản bác: Zenodo cuối tuần không giảm, giống trung tâm máu hơn bệnh viện. Hai bộ dữ liệu trùng nhau giai đoạn 2016–10/2017 nên kiểm tra được nếu có số liệu. Đã thêm lưu ý vào các nhận xét "trung tâm máu khác bệnh viện" ở tài liệu 13. Ví dụ số của Luo & Chen 2021 giả định nhu cầu gấp 2–4 lần mức dữ liệu thật mà không giải thích. Chưa đọc phụ lục bài Mirjalili.

## 03/12/2026 (thứ Năm)

### Làm tiếp các việc còn mở của tài liệu 14, 15
- **Làm:**
  - Tìm bản mở của các bài còn thiếu qua OpenAlex và Europe PMC. Đọc được bài POMS 2022 (qua luận án tiến sĩ của Mirjalili, ĐH Toronto) và Oliveira & Reis 2020 (`467a355`).
  - Kiểm định điểm gãy Zenodo, tìm lý do Malaysia lệch, đối chiếu Hari Raya với lịch nghỉ chính thức, kiểm tra giấy phép dữ liệu (`8c219ac`).
  - Giải thích các thuật ngữ còn thiếu ở tài liệu 09 (`0e60327`). Sửa câu "không ghi nguồn" về code bài Zenodo: chỉ gói code không ghi, bài báo có trích dẫn (`e96fb69`).
- **Phát hiện:**
  - **Bài POMS 2022 (Hamilton, tiểu cầu theo ngày):** dự báo rất khó (bệnh viện nhỏ dùng khoảng 5 đơn vị/ngày, 52 feature chỉ giải thích được 17% biến động). "Học thẳng ra quyết định" chỉ hơn "dự báo bằng Lasso rồi đặt" 6% khi chi phí thiếu thấp, thua khi chi phí thiếu cao. Bài này đánh giá theo thời gian (train 2015–16, test 2017).
  - **Zenodo:** điểm gãy 06/2018 không có ý nghĩa thống kê (p ≈ 0,86).
  - **Malaysia:** phần lệch 10% số ngày là do 7 dòng không tên cơ sở có số liệu từ 13/06/2024, không được tính vào tổng toàn quốc. Ngày thấp nhất mỗi năm 2015–2025 rơi đúng ngày nghỉ Hari Raya Puasa ở 11/11 năm.
  - **Giấy phép:** chỉ file trên data.gov.my có CC BY 4.0. File Malaysia lấy từ GitHub (theo cơ sở, theo bang đủ cột) được Bộ Y tế gọi là "Open Data" nhưng không ghi giấy phép cụ thể. Dữ liệu Ghana **không có văn bản cấp phép**.
- **Sửa:** tài liệu 15 gán nhầm con số "hủy 4,01% → 2,54%" cho bài POMS; thật ra là của bài Mirjalili et al. 2022 trên tạp chí Transfusion, theo bảng của scoping review.
- **Chưa chắc chắn:**
  - Số liệu bài POMS lấy từ luận án, chưa so với bản in trên tạp chí.
  - Lịch Hari Raya lấy từ thư viện `holidays`, chưa so với công báo.
  - 7 dòng không tên ở Malaysia là cơ sở mới hay số trùng thì nguồn không nói.
  - Bản AAM bài Liang có giấy phép CC BY, nhưng trang tải chặn tải tự động; mở bằng trình duyệt thì tải được.

### Phân tích sâu dataset công khai và các bài tiền thân (tài liệu 14, 15)
- **Làm:**
  - Tải thêm dữ liệu công khai vào `data/external/` (không commit, có mã SHA-256): Malaysia theo bang và theo 22 cơ sở, dữ liệu tháng của bệnh viện Ghana; kiểm tra Kaggle và BloodBank-AI.
  - Viết 3 script chỉ mô tả dữ liệu (`notebooks/06`–`08`) và [tài liệu 14](notes/14-phan-tich-dataset-cong-khai.md) (`04770ee`).
  - Lấy danh sách tham khảo của bài gốc Zenodo qua Crossref, đọc các bài tiền thân và 7 bài dự báo/tồn kho máu khác, viết [tài liệu 15](notes/15-bai-bao-tien-than-va-lien-quan.md) (`e4382b2`). Thêm tên riêng vào danh sách bỏ qua của script kiểm tra thuật ngữ (`3383de3`, `58db92f`).
- **Phát hiện:**
  - Zenodo: mùa vụ theo tháng gần như không lặp lại giữa các năm; Tết làm nhu cầu gần bằng 0 vài ngày nhưng 3–4 ngày trước Tết tăng gấp 1,6–2,9 lần (dự trữ trước kỳ nghỉ). Tổng nhiều ngày dao động mạnh hơn mức "các ngày độc lập" 1,2–1,7 lần, còn cộng P95 từng ngày thì dư 5–10% so với P95 thật của cả chu kỳ: dự báo theo chu kỳ phải tính thẳng, không ghép từ ngày.
  - Malaysia: tiểu cầu gạn tách gần như không thu vào Chủ nhật, tăng hẳn một mức từ 2020; ngày thấp nhất mỗi năm rơi vào lễ Hari Raya (lễ theo âm lịch, giống Tết).
  - Ghana: số tháng thiếu khớp bài báo, nhưng không tái lập được ADF và kết luận "chuỗi dừng" đổi theo cách kiểm định. Có cột cung `QTY_SUPPLIED` bài báo không nhắc.
  - Code của bài Zenodo: `DNN.py` sửa lại từ code công khai của Oroojlooyjadid (403/1.250 dòng trùng); gói code Zenodo không ghi nguồn, còn bài báo có trích dẫn Oroojlooyjadid; `RF.py` không phải random forest. Bài tiền thân Bertsimas & Kallus đánh giá theo thời gian và có feature lag, bài Zenodo thì không.
- **Sửa:** tài liệu 13 ghi nhầm ngày thấp bất thường là 17/06/2017; đúng là **23/06/2017**, theo cột ngày gốc trong file (`d25a691`). Tài liệu 13 trỏ các chỗ "phỏng đoán" về nguồn gốc code sang bằng chứng ở tài liệu 15 (`e61f819`).
- **Chưa chắc chắn:** giấy phép của file Malaysia theo cơ sở và dữ liệu Ghana (repo không có file giấy phép); ý nghĩa cột cung ở Ghana; đối chiếu Hari Raya dựa trên lịch Eid al-Fitr, chưa đối chiếu lịch nghỉ chính thức. Chưa đọc được Abolghasemi 2023, Oliveira & Reis 2020, toàn văn Liang 2026.

### Tổng quan dataset Zenodo và 9 bài báo liên quan (tài liệu 13)
- **Làm:** viết [tài liệu 13](notes/13-tong-quan-dataset-zenodo-va-bai-bao.md) tóm tắt dataset Zenodo (hình dạng, cột, đặc điểm nhu cầu, giả định, code của tác giả) và 9 bài báo, có bảng so sánh. Script [`notebooks/05_eda_zenodo.py`](../notebooks/05_eda_zenodo.py) tính lại mọi con số về dataset từ file zip gốc, chỉ mô tả dữ liệu, không train model (`e4352db`). Thêm tên tác giả và chữ trong tên bài báo vào danh sách bỏ qua của script kiểm tra thuật ngữ (`4cdbffc`).
- **Phát hiện:**
  - Tìm được bài gốc của dataset: IEEE Transactions on Engineering Management (2026). Tóm tắt bài ghi dữ liệu của **một trung tâm máu khu vực**, không phải một bệnh viện như tài liệu 03 ghi. Chưa đọc được toàn văn.
  - Tác giả **chia train/test ngẫu nhiên 70/30**: ngày test nằm rải ở mọi tháng, xen giữa các ngày train. Kết quả trong bài vì vậy lạc quan hơn một dự báo thật.
  - Cột ngày có trong 2 file phụ xác nhận trực tiếp lỗi lệch tên cột thứ (+1 ngày) và ngày thiếu 01/03/2019.
  - Nhu cầu tăng 43% từ 2016 đến 2019; Tết làm nhu cầu giảm khoảng một nửa, và có năm tăng vọt ngay trước Tết; cuối tuần không giảm; thời tiết gần như không liên quan.
  - Code của tác giả không tái lập được (thiếu file, sai chỉ số cột) và có 2 chỗ trông như lỗi.
  - Câu "bài Đài Loan cho thấy ETS/ARIMA thắng ANN" trong tài liệu 03 nói quá: bài đó dự báo nguồn cung, ANN chỉ được đo bằng R², không có tập test riêng.
- **Sửa ngay sau đó** (commit `fix(notes)` kế tiếp): thêm một ngày thấp bất thường (09/03/2019), bỏ câu gán cách chia cho `train_test_split` (số dòng test không khớp cách làm tròn của hàm này), ACF lag 364 chủ yếu do xu hướng, thêm phân tích 7 ngày trước Tết, sửa vài câu nói quá về các bài báo.
- **Chưa chắc chắn:** nước và tên trung tâm máu; cách hiểu 4 cửa sổ dữ liệu của tác giả; nguồn gốc code (phỏng đoán từ cấu trúc). Chưa sửa tài liệu 03, chỉ ghi đính chính trong tài liệu 13.

### Sửa đầu vào: dữ liệu bệnh viện là nhật ký cấp phát, không phải bảng tổng theo ngày
- **Phát hiện:** contract 0.1 (`0264aea`) coi file bệnh viện là bảng tổng theo ngày có cả số nhận về và tồn kho. Thực tế đầu vào là **nhật ký cấp phát ở mức bệnh nhân, đã ẩn danh tại nguồn**; số nhận về, tồn kho, số hủy chưa chắc có.
- **Sửa:** contract 0.2 cho nhật ký: mỗi dòng là một lần cấp phát (`ISSUE`) hoặc trả về (`RETURN`), có thời điểm. Khai báo mỗi dòng là một túi hay có cột `quantity` (số nguyên ≥ 1), giờ chốt ngày, cách ghi dòng trả, và khoảng thời gian file phủ (thay cho quy tắc "đủ dòng mỗi ngày"). Code tự gộp thành số xuất / trả theo ngày nghiệp vụ. Bỏ số nhận về, tồn kho, số hủy và kiểm tra cân bằng tồn kho. Loader đổi tên thành `hospital_log`.
- **Kiểm tra:** 33 test cho dữ liệu bệnh viện, trong đó có một nhật ký viết tay để kiểm tra chính xác cách chia ngày theo giờ chốt. Bảy kiểm tra ngược đều bị test bắt.
- **Tài liệu:** sửa [tài liệu 11](notes/11-hop-dong-du-lieu-benh-vien.md) và các chỗ trong [tài liệu 12](notes/12-de-xuat-target-chu-ky-dat-mau.md) dựa vào tồn kho và số nhận về. Mã bệnh nhân / mã yêu cầu đã ẩn danh ghi thành câu hỏi mở, chưa code. Hai câu lấy từ phỏng vấn trong tài liệu 11 và 12 giữ nguyên, chờ quyết định.
- **Chưa chắc chắn:** nhật ký thật có ghi giờ từng sự kiện không; mỗi dòng là một túi hay một lần yêu cầu; mô phỏng tồn kho sẽ phải giả định tồn đầu kỳ và mức bù nếu bệnh viện không xuất riêng được.

## 02/12/2026 (thứ Tư)

### Data contract cho dữ liệu bệnh viện, dữ liệu giả, đề xuất target theo chu kỳ
- **Làm:** đối chiếu tài liệu 06 với bảng dữ liệu trong kế hoạch, chốt danh sách trường và viết data contract 0.1 ([tài liệu 11](notes/11-hop-dong-du-lieu-benh-vien.md)); code kiểm tra contract, loader `hospital_daily` và bộ sinh dữ liệu giả (`0264aea`). Viết đề xuất target theo chu kỳ đặt máu và hàm chi phí, **chưa code** ([tài liệu 12](notes/12-de-xuat-target-chu-ky-dat-mau.md)).
- **Quyết định trong contract:** ô trống = không biết, khác 0; thiếu dòng là lỗi (ngày không có hoạt động phải ghi 0); cột lạ bị từ chối; giờ chốt ngày và cách ghi ngày trả về phải khai báo; lệch cân bằng tồn kho chỉ cảnh báo.
- **Phát hiện:** lượng ròng (xuất − trả về) theo ngày có thể âm, mà bước kiểm tra hiện tại dừng khi gặp số âm. Đây là một lý do để chuyển sang target theo chu kỳ.
- **Kiểm tra:** 20 test mới, tổng **59 test** đạt. Ba kiểm tra ngược (cố tình cho code coi ô trống là 0, cho thiếu dòng, nhận cột lạ) đều bị test bắt. Pipeline chạy hết trên dữ liệu giả, kết quả chỉ nằm trong `data/private_reports/`.
- **Chưa chắc chắn:** contract chưa được bệnh viện xem; mọi mô tả quy trình đặt máu đến từ phỏng vấn; MLflow vẫn chép báo cáo vào `mlruns/` (git bỏ qua nhưng nằm ngoài `data/private_reports/`).

## 01/12/2026 (thứ Ba)

### Gộp ETS/SARIMA, khóa phiên bản thư viện, chặn kết quả bệnh viện, chạy lại v2
- **Làm:** commit ETS/SARIMA ở nhánh `wip/ets-sarima` (`bd60528`), gộp vào `main` trên v3 (`d37f577`), gộp sạch. Cài môi trường trên Windows (Python 3.12.10), **39 test** đều đạt.
- **Phát hiện và sửa:** test mới cho thấy `StatsModel` (ETS) âm thầm trả về giá trị rỗng cho mọi ngày sau một ngày chưa biết `y` → dùng chính dự báo của ngày đó thay cho `y`; bỏ dòng rỗng ở cuối tập train; báo lỗi nếu rỗng ở giữa hoặc hở ngày (`d13c3b9`).
- **Làm:** khóa phiên bản chính xác trong `requirements.lock.txt` (`c41eac9`), vì `requirements.txt` chỉ ghi phiên bản tối thiểu.
- **Làm:** báo cáo của pipeline chứa giá trị thật theo ngày, nên nguồn nào không nằm trong danh sách công khai chỉ được ghi vào `data/private_reports/`; code kiểm tra trước khi đọc dữ liệu (`773dff9`). Đổi quy tắc: hỏi trước mỗi lần push (`d682edd`).
- **Chạy lại v2** trên đúng file Zenodo cũ (trùng sha256), kết quả ghi vào thư mục không commit:
  - Baseline và kiểm tra dữ liệu giống hệt; chỉ gradient boosting lệch nhẹ. Phương án rẻ nhất: 4.582,69 → **4.589,29**/ngày (+0,14%); lệch chi phí lớn nhất 0,71% (`gradient_boosting_q`). Thứ hạng và phân vị chọn (0,80) không đổi.
  - Code cũ `48a22a9` và code mới cho kết quả giống hệt nhau trên máy này → lệch do môi trường (thư viện hoặc hệ điều hành), không do code.
- **ETS/SARIMA trên Zenodo 2019 (chuỗi tổng, dự báo điểm):** MAE 14,88 và **14,53**, so với gradient boosting 15,02. Chi phí đặt hàng 5.224 và 5.292/ngày: rẻ hơn các dự báo điểm khác, đắt hơn các cách đặt theo phân vị.
- **Chưa chắc chắn:** chưa biết thư viện nào gây lệch; `requirements.lock.txt` chưa thử trên macOS/Linux; chưa chạy lại v3 và Malaysia; năm 2019 đã được dùng nhiều lần nên so sánh trên 2019 không còn là kiểm tra độc lập.

---

## 29/11/2026 (Chủ nhật)

### Phiên bản 3: vận hành hệ thống (registry, dự báo mỗi đêm, giám sát, tự train lại, API)
- **Làm:** thư mục `src/bloodcast/ops/`: kho vận hành SQLite, model registry trên MLflow (alias champion/challenger), giám sát (chi phí, tỷ lệ đủ hàng, PSI), cảnh báo, train lại theo lịch hoặc khi hiệu suất xấu, quality gate, shadow 14 ngày, promote/reject. API FastAPI chỉ đọc. Mô phỏng vận hành cả năm 2019 cho 2 kịch bản: dữ liệu thật và nhu cầu tăng 40% từ tháng 7 (giả lập). Thêm 4 test (tổng 18). Mô tả cho báo cáo: tài liệu 10 (`notes/10-van-hanh-v3.md`, đã xóa).
- **Kết quả:** năm bình thường, hệ thống không thay model (4 challenger đều bị reject) → đúng, vì không có lợi. Kịch bản nhu cầu tăng 40%: tự phát hiện sau 3 tuần, đổi model ngày 30/08, chi phí nửa cuối năm thấp hơn **26%** so với giữ model cũ.
- **Phát hiện và sửa:**
  - Lần chạy đầu bị **báo động giả quá nhiều**: 104 cảnh báo CRITICAL, train lại mỗi 2 tuần. Nguyên nhân: PSI 28 ngày quá nhiễu, cảnh báo lặp lại mỗi ngày, drift được phép kích hoạt train lại. Đã sửa: PSI 56 ngày; mỗi sự cố báo 1 lần; chỉ hiệu suất thật kích hoạt train lại. Còn 9 cảnh báo.
  - MLflow 3 không lưu được model gradient boosting bằng định dạng mặc định `skops` → chuyển sang `cloudpickle`.
  - Thiếu tên model trong cấu hình làm lỗi lần chạy đầu → đã thêm.
  - Hàm tạo feature giờ giữ lại dòng chưa có nhu cầu (ngày cần dự báo); kết quả v1, v2 không đổi.
  - Khi push thì gặp commit mới của bạn cùng nhóm (tài liệu 09 lộ trình học) → đặt commit của mình lên sau, đổi tài liệu v3 thành số **10** để không trùng, gộp nhật ký giữ cả hai mục.
  - Sau khi gộp, mã commit ghi trong báo cáo không còn tồn tại trên GitHub → sửa cách ghi vết: lấy **commit gần nhất có thay đổi code** thay vì commit hiện tại, chạy lại 2 kịch bản (kết quả giống hệt).
- **Chưa chắc chắn:** độ trễ phản ứng khoảng 2 tháng, phụ thuộc ngưỡng và độ dài shadow (chọn theo kinh nghiệm); kịch bản drift là giả lập.

### Lộ trình học theo kết quả quiz — tài liệu 09 (`notes/09-lo-trinh-hoc-ML-MLOps.md`, đã xóa)
- **Làm:** Thịnh làm quiz đầu vào 22 câu, được 13/22 (hạ tầng 9/10, dữ liệu và model 1/8). Viết tài liệu 09: kết quả từng module, phân vai, thứ tự học, và điều kiện hoàn thành gắn với code trong repo.
- **Phát hiện:**
  - Hai câu trả lời sai (lag 12, cách chia train/test cho chuỗi thời gian) nguy hiểm hơn các câu "Chưa biết", vì mình tưởng là đúng. Câu chia train/test chính là lỗi đã chỉ ra ở luận văn tham khảo.
  - Pipeline **chưa có ETS và SARIMA**, dù findings.md hứa dùng làm baseline.
  - Đề cương `DC KLTN0127` là đề tài cũ (mạng xã hội học tập). Người dùng xác nhận đề tài đã chính thức đổi sang dự báo nhu cầu máu.
- **Điều chỉnh so với lộ trình gốc:** nhóm chỉ cần **hiểu**, phần xây dựng do Claude làm. Vì vậy mọi điều kiện "Xong khi" đổi từ "tự làm được X" thành "giải thích được X trong repo".
- **Chưa chắc chắn:** chưa có kết quả quiz của bạn cùng nhóm nên chưa chốt ai phụ trách dữ liệu và model. Không có Python trong môi trường lần này nên không chạy được script `check_glossary.py`; phần thuật ngữ được kiểm tra thủ công bằng grep.

### Pipeline phiên bản 2: ngày lễ, đặt hàng theo phân vị, chạy thêm dữ liệu Malaysia
- **Làm:** thêm feature ngày lễ (lịch nghỉ Trung Quốc trong `configs/holidays_cn.yaml`), model dự báo phân vị để đặt hàng, chọn phân vị trên năm validation 2018, chạy cùng pipeline trên dữ liệu Malaysia bằng `configs/malaysia.yaml`. Thêm 6 test (tổng 14). Mô tả cho báo cáo: tài liệu 08 (`notes/08-pipeline-v2.md`, đã xóa).
- **Kết quả (năm 2019):** chi phí đặt hàng giảm **18,3%** so với phương án tốt nhất của v1 (5.612 → 4.583/ngày), số ngày thiếu giảm từ 172 xuống 113. Feature ngày lễ chỉ cải thiện sai số khoảng 2%. → Đổi chính sách đặt hàng quan trọng hơn đổi model.
- **Phát hiện:** model phân vị bị "đặt hụt": nhắm 0,71 nhưng chỉ đủ hàng 62% số ngày; phân vị rẻ nhất trên năm 2018 là 0,80. Trên dữ liệu Malaysia, "cùng thứ tuần trước" mạnh hơn "hôm qua" (ngược với tiểu cầu), gradient boosting tốt nhất (MASE ~0,65).
- **Kiểm tra:** chạy lại cấu hình v1 bằng code v2 cho kết quả giống hệt (lệch 0), nên giữ nguyên báo cáo v1. Báo cáo v2 nằm riêng ở `reports/zenodo-platelet-v2/`.
- **Chưa chắc chắn:** lịch nghỉ lễ Trung Quốc là giả định, vì chưa xác nhận dữ liệu đến từ Trung Quốc; chi phí tính theo ngày, không mang tồn kho sang hôm sau.

### Dựng pipeline phiên bản 1 trên dữ liệu Zenodo
- **Làm:** package `src/bloodcast/` gồm 6 bước: ingest → kiểm tra dữ liệu → feature → backtest → đánh giá → báo cáo. Cấu hình ở `configs/zenodo.yaml`, kết quả tự sinh ở `reports/zenodo-platelet/`, mọi lần chạy ghi lên MLflow (`mlflow.db`, không commit). 8 test tự động, trong đó 4 test chứng minh feature không dùng thông tin tương lai. Mô tả chi tiết cho báo cáo: tài liệu 07 (`notes/07-pipeline-v1.md`, đã xóa).
- **Phát hiện về dữ liệu:** lần chạy đầu, pipeline **tự dừng** vì ngày dựng lại không khớp cột tháng. Nguyên nhân: cột thứ trong tuần trong file bị đặt tên lệch một ngày, và thiếu ngày 01/03/2019. Đã sửa cách dựng ngày (bắt đầu 01/01/2016), điền ngày thiếu và loại ngày đó khỏi đánh giá. Biểu đồ còn cho thấy nhu cầu tụt mạnh đúng dịp Tết Nguyên Đán 2019 → càng chắc dữ liệu từ Trung Quốc.
- **Kết quả (năm 2019):** gradient boosting chính xác nhất (MAE 15,4, tốt hơn naive khoảng 9%), nhưng hay dự báo thấp nên chi phí đặt hàng lại cao hơn trung bình 7 ngày. Chuỗi cấp cứu (hơn nửa số ngày bằng 0) khó dự báo.
- **Sửa:**
  - Dùng gradient boosting của scikit-learn thay LightGBM, vì LightGBM trên macOS cần cài `libomp` vào hệ thống.
  - Thời tiết của ngày thiếu làm mất thêm một ngày test → điền bằng thời tiết hôm trước.
  - Sửa câu sai về ngày bắt đầu dữ liệu trong tài liệu 03.
- **Việc tiếp theo đề xuất:** đặt hàng theo phân vị ~71% thay vì trung bình, thêm feature Tết, thêm ETS/SARIMA, chạy thử trên dữ liệu Malaysia.

### Xác định ý nghĩa cột D1, D2 của bộ dữ liệu Zenodo
- **Làm:** đọc metadata Zenodo (không có mô tả hay link bài báo), tìm tóm tắt bài báo trên mạng, đọc code đi kèm (chỉ đọc, không chạy).
- **Phát hiện:** bài báo về đặt mua **tiểu cầu** với 2 loại nhu cầu: cấp cứu (ưu tiên) và thường. Code xác nhận `D1` được đáp ứng trước và bị phạt nặng hơn khi thiếu (1000 so với 500; dư bị phạt 200) → **`D1` = tiểu cầu cấp cứu, `D2` = tiểu cầu thường**.
- **Ý nghĩa:** bộ Zenodo trở thành ứng viên **dữ liệu chính** trong lúc chờ dữ liệu bệnh viện: thật, theo ngày, 4 năm, đúng chế phẩm khó nhất, có sẵn chi phí để mô phỏng tồn kho.
- **Chưa chắc chắn:** tên bệnh viện (nhiều khả năng ở Trung Quốc vì code chú thích tiếng Trung), tạp chí đăng bài; chưa đọc được bản đầy đủ của bài báo.
- **Quyết định của người dùng:** giữ file Madhya Pradesh trên máy (đã nằm trong `data/`, không bị commit), không xóa.

### Mở 2 file dữ liệu cấp phát máu
- **Làm:** tải về `data/external/` (không commit) và kiểm tra file Excel Madhya Pradesh (GitHub) và file zip trên Zenodo. Kết quả chi tiết ở [tài liệu 03, mục 3.6](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md).
- **Phát hiện — file Madhya Pradesh:** dữ liệu thật, gộp được theo ngày (211 ngày, ~17 túi/ngày, gần hết là hồng cầu), **nhưng có họ tên và mã bệnh nhân thật** bị công khai trái phép → **không dùng**. Khi kiểm tra chỉ in số liệu tổng hợp, không ghi thông tin bệnh nhân vào tài liệu nào.
- **Phát hiện — file Zenodo:** nhu cầu máu thật theo ngày, 1.460 ngày (2016–2019), có thời tiết và lịch, không có thông tin bệnh nhân, giấy phép CC BY 4.0 → **dùng được**. Chưa biết bệnh viện nào và 2 cột nhu cầu `D1`, `D2` là gì; không tìm thấy bài báo gốc.
- **Thêm:** cài `openpyxl` vào `.venv` để đọc file Excel.

### Lập danh sách dữ liệu cần xin bệnh viện
- **Làm:** tài liệu 06 (`notes/06-danh-sach-du-lieu-can-xin.md`, đã xóa): các trường dữ liệu cần xin, chia 3 mức ưu tiên (mức 1: ngày, chế phẩm, nhóm máu, số đơn vị xuất là đủ làm đề tài), kèm câu hỏi nên hỏi thêm và lưu ý pháp lý.
- **Lý do:** nhóm có người quen làm ở khoa Máu của một bệnh viện, cần danh sách rõ ràng để hỏi.
- **Lưu ý:** chỉ xin số liệu tổng hợp theo ngày, không xin thông tin bệnh nhân; vẫn cần bệnh viện đồng ý trước khi dùng cho khóa luận.

### Tìm dữ liệu máu cấp phát (blood issues)
- **Làm:** tìm riêng dữ liệu số đơn vị máu **cấp phát** cho bệnh viện (gần với nhu cầu hơn số lượt hiến): web, GitHub, Zenodo, cơ quan máu của Anh, Úc, Hồng Kông, Việt Nam. Kết quả ghi ở [tài liệu 03, mục 3.6](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md).
- **Phát hiện:**
  - Gần bài toán nhất: file Excel trên GitHub về yêu cầu và cấp phát máu ở các bệnh viện bang Madhya Pradesh (Ấn Độ), 12/2025–7/2026. README nói là dữ liệu thật, nhưng là project sinh viên, không ghi nguồn gốc, không có giấy phép, chỉ khoảng 8 tháng.
  - Một file zip trên Zenodo đi kèm nghiên cứu về đặt mua máu (CC BY 4.0), trang không mô tả nội dung.
  - Úc chỉ công bố số liệu theo năm; Anh, Hồng Kông, Việt Nam không có bảng dữ liệu công khai.
- **Chưa làm:** chưa tải và mở 2 file trên để kiểm tra, chờ người dùng đồng ý tải. Trang của Cơ quan Máu quốc gia Úc bị timeout khi đọc.

### Viết hướng dẫn xin quyền MIMIC-IV — `80adcc3`
- **Làm:** tài liệu 05 (`notes/05-huong-dan-xin-quyen-mimic-iv.md`, đã xóa): 4 bước (tài khoản PhysioNet → khóa CITI → nộp đơn credentialing → ký DUA, tải dữ liệu), cách tính nhu cầu máu theo ngày từ bảng `inputevents`.
- **Kiểm tra:** đọc trực tiếp trang PhysioNet: bản mới nhất là **MIMIC-IV v3.1** (10/2024), yêu cầu khóa CITI *Data or Specimens Only Research*, nộp completion report chứ không phải certificate.
- **Chưa chắc chắn:** trang không ghi các trường của đơn credentialing và thời gian duyệt → trong tài liệu ghi là ước tính. Các `itemid` của chế phẩm máu lấy theo các nghiên cứu trước, phải đối chiếu lại với `d_items` khi có dữ liệu.
- **Lưu ý quan trọng:** DUA cấm chia sẻ dữ liệu, nên không đưa dữ liệu MIMIC dạng từng dòng cho công cụ AI (kể cả Claude).

### Tải và xem thử dữ liệu hiến máu Malaysia — `e0d0e45`
- **Làm:** tải 2 file CSV từ data.gov.my về `data/external/malaysia/` (không commit), viết script [`notebooks/01_eda_malaysia_donations.py`](../notebooks/01_eda_malaysia_donations.py), vẽ [biểu đồ tổng quan](figures/malaysia_donations_overview.png). Tạo `.venv` và `requirements.txt` (pandas, matplotlib).
- **Phát hiện:**
  - Dữ liệu theo ngày từ 01/01/2006 đến 28/11/2026, không thiếu ngày nào; có bản theo 13 bang.
  - Chủ nhật đông nhất (~2.100 lượt), thứ Hai và thứ Sáu thấp nhất (~870–900).
  - 6 ngày bằng 0 đều là ngày lễ (Tết Nguyên Đán, bầu cử, Hari Raya) → giống hiệu ứng Tết ở Việt Nam.
  - COVID-19 (3–5/2020) làm số lượt giảm mạnh → dùng thử phát hiện drift được.
- **Hạn chế:** đây là số lượt **hiến** (nguồn cung), không phải số máu bệnh viện **dùng** (nhu cầu). Chỉ dùng để dựng và thử pipeline.

### Tìm dataset nhu cầu máu công khai — `b417f16`
- **Làm:** tìm trên web, Kaggle, GitHub, trang các bộ y tế; đọc phần công bố dữ liệu của các paper.
- **Phát hiện:** **không có** bộ dữ liệu thật nào về nhu cầu máu của bệnh viện được công khai. Các nghiên cứu dùng dữ liệu thật (Stanford, Canada, Aachen) không công bố vì có thông tin bệnh nhân. Dùng được: dữ liệu hiến máu Malaysia (thật, mở), MIMIC-IV (thật, phải xin quyền), vài bộ trên Kaggle/GitHub (giả lập hoặc không rõ nguồn gốc).
- **Quyết định:** dựng pipeline trên dữ liệu Malaysia + dữ liệu giả lập; đăng ký MIMIC-IV làm phương án dự phòng. Ghi vào tài liệu [03, mục 3.6](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md).
- **Không đọc được:** bài báo Ghana (Twumasi 2022), trang JMIR và MDPI chặn truy cập tự động → chưa kiểm tra được phần dữ liệu của các bài này.

### Làm slide cho buổi báo cáo 02/12 — `e24da8c`
- **Làm:** bộ 12 slide trên Claude Artifact: [MLOps dự báo nhu cầu máu — Báo cáo 02/12](https://claude.ai/artifact/SQHfx269Mqp8aFVz4EY5gn). Mỗi slide có speaker notes để đọc theo khi trình bày. Link được ghi trong file báo cáo họp (`meetings/2026-12-02-bao-cao-thu-4.md`, đã xóa).
- **Theo yêu cầu:** chỉ trình bày những gì đã tìm hiểu (bài toán + quy trình MLOps + hướng giải quyết + kế hoạch), không chuẩn bị phần đối đáp.
- **Còn thiếu:** tên 2 sinh viên và tên thầy ở slide bìa đang để trống. Claude chưa xem được slide hiển thị thật (trình duyệt chưa đăng nhập claude.ai), nên cần mở xem lại một lượt.

### Thêm CLAUDE.md và quy ước commit — `66e605c`
- **Làm:** file [CLAUDE.md](../CLAUDE.md) ở gốc repo, Claude Code tự đọc mỗi lần mở dự án. Quy định: tự commit và push sau mỗi thay đổi, không hỏi lại; commit message tiếng Anh theo Conventional Commits; không force push hay xóa branch khi chưa hỏi; không commit dữ liệu.

### Đổi cách giải thích thuật ngữ (lần cuối) — `f4fc336`, `4f3d539`
- **Diễn biến:** cách trình bày thuật ngữ đã đổi 3 lần theo góp ý:
  1. Mỗi tài liệu có bảng đầy đủ ở đầu → lặp lại nhiều.
  2. Gom vào một file chung `00-thuat-ngu.md` → phải chuyển qua lại giữa các file, mất công.
  3. **Hiện tại:** mỗi tài liệu có bảng ở đầu nhưng **chỉ gồm từ mới**, từ đã giải thích ở tài liệu trước không nhắc lại. Đã xóa file chung.
- **Cách chia:** script tìm tài liệu đầu tiên có nhắc đến mỗi từ, đặt từ đó vào tài liệu ấy. Kết quả: 01 có 203 từ, 02 có 51, 03 có 49, 04 có 41, báo cáo họp có 2.
- **Công cụ:** skill `glossary-sync` (trong `.claude/skills/`) với 2 script: `check_glossary.py` báo từ còn thiếu hoặc bị lặp, `sort_glossary.py` xếp bảng theo A–Z. Claude tự chạy, người dùng không cần làm gì.

---

## 28/11/2026 (Thứ 7)

### Khởi tạo repo — `dc3e351`
- **Làm:** tạo cấu trúc thư mục (xem [README](../README.md)), `.gitignore` chặn `data/` và `models/`, tạo repo **private** `octguy/thesis-blood-demand-mlops` trên GitHub.
- **Sửa:** commit đầu tiên ban đầu viết bằng tiếng Việt → viết lại bằng tiếng Anh và force push (repo còn mới, chưa ai lấy code nên an toàn).
- **Lưu ý:** repo có PDF sách O'Reilly và luận văn của người khác (có bản quyền) → **không được chuyển repo sang public**.

### Kiểm tra lại bảng thuật ngữ
- **Phát hiện và sửa:**
  - 109 dòng sai thứ tự A–Z do lỗi chèn của script lần trước → viết script sắp xếp, xếp lại toàn bộ.
  - Một số giải thích dùng từ chưa được giải thích (CSDL, server, attention, PyTorch, scikit-learn, HTML) → viết lại hoặc bổ sung từ đó.
  - Script kiểm tra ban đầu cắt nhầm từ tiếng Việt có dấu ("thuyết" thành "thuy") và báo nhầm từ tiếng Việt không dấu ("giai", "doanh") → sửa cách tách từ, thêm danh sách bỏ qua.

### Viết tài liệu quy trình MLOps chi tiết — tài liệu [04](notes/04-quy-trinh-mlops-chi-tiet.md)
- **Lý do:** tài liệu 01 tóm tắt cả cuốn sách, nhưng yêu cầu là **quy trình** MLOps → viết riêng 10 bước (B1–B10), mỗi bước có việc cần làm, đầu ra, điều kiện hoàn thành, lỗi thường gặp, áp dụng cho đề tài máu.
- **Kiểm tra:** đối chiếu số trang và nội dung với sách (6 bước vòng đời tr.34, 4 giai đoạn học liên tục tr.274–279, 8 loại thông tin cần lưu cùng model tr.322, các loại trigger tr.279).

### Đọc tài liệu thầy đưa, viết tài liệu 01–03 và dàn ý báo cáo
- **Làm:** đọc hết sách *Designing Machine Learning Systems* (Chip Huyen) và luận văn mẫu; viết [01](notes/01-tom-tat-sach-DMLS-MLOps.md) (tóm tắt sách), [02](notes/02-nhan-xet-luan-van-tham-khao.md) (nhận xét luận văn), [03](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md) (hướng giải quyết, dữ liệu, kế hoạch 4 tuần), dàn ý báo cáo 02/12 (`meetings/2026-12-02-bao-cao-thu-4.md`, đã xóa).
- **Phát hiện ở luận văn mẫu** (chi tiết ở tài liệu 02, mục 4):
  - Mâu thuẫn về cách chia dữ liệu: nói chia theo thời gian nhưng code dùng `train_test_split` ngẫu nhiên → có thể bị data leakage.
  - Chọn ngưỡng ngay trên tập test.
  - Không có baseline đơn giản hoặc model dạng cây.
  - Số liệu lệch giữa các chương (ngưỡng 0,70 và 0,79; kích thước model; Lift 1,1 không khớp Recall@10% = 0,53).
- **Kiểm tra nguồn:** xác nhận trên mạng 5 paper chính về dự báo nhu cầu máu (Guan 2017, Motamedi 2024, Twumasi 2022, Shih & Rajendran 2019, Fanoodi 2019) có thật và đúng thông tin.

---

## Việc đang chờ

| Việc | Ai làm | Ghi chú |
|---|---|---|
| Điền tên vào slide bìa, mở xem lại slide | Nhóm | Trước 02/12 |
| Hỏi người quen ở khoa Máu theo danh sách tài liệu 06 | Nhóm | Hỏi cả phần mềm đang dùng và thủ tục xin phép |
| Báo cáo thầy, hỏi về dữ liệu bệnh viện | Nhóm | Tối thứ 4, 02/12. Ghi câu trả lời vào cuối file báo cáo họp |
| Đăng ký MIMIC-IV (mỗi người tự làm) | Nhóm | Theo tài liệu 05. Báo trước cho thầy về email xác nhận |
| Mời bạn cùng nhóm vào repo GitHub | Nhóm | Settings → Collaborators |
| Hỏi thầy: khóa luận là hệ thống MLOps, demo trên tiểu cầu Zenodo, nghiệp vụ bệnh viện thành chương riêng, có được không | Nhóm | Tài liệu 18. Nhóm đã chọn cách này ngày 06/12 |
| Hỏi tác giả bài Liang 2026: D1/D2 đếm theo túi hay đơn vị điều trị | Nhóm | Hiện ghi "đơn vị" trên dashboard (tài liệu 18, mục 6) |
| Hỏi khoa Máu có dự trữ máu trước Tết không | Nhóm | Zenodo cho thấy nhu cầu tăng mạnh 3–4 ngày trước Tết (tài liệu 14, mục 1.7) |
| Quyết định có dùng Malaysia theo cơ sở / Ghana làm dữ liệu thử thêm không | Nhóm | Bằng chứng cho câu hỏi "tháng hay ngày" ở tài liệu 14, mục 6. Hai nguồn này **không có giấy phép**: muốn đưa số vào báo cáo thì phải hỏi chủ dữ liệu |
| Quyết định có sửa tài liệu 03 về bài Đài Loan, và có ghi "Nam Ninh" vào các chỗ gọi nguồn Zenodo là "bệnh viện" (tài liệu 03, 07, 08, `configs/holidays_cn.yaml`) không | Nhóm | Toàn văn bài Liang (04/12) xác nhận nguồn là **một bệnh viện** ở Nam Ninh, nên cách gọi "bệnh viện" là đúng; đính chính "trung tâm máu" ở tài liệu 13 đã sửa lại. Câu về bài Đài Loan vẫn chỉ ghi trong tài liệu 13 |
| Chạy ETS/SARIMA trên dữ liệu Malaysia; quyết định có đưa kết quả ETS/SARIMA vào `reports/` không | Nhóm | Đã có code và kết quả Zenodo (01/12), chưa commit báo cáo. Chạy lại 06/12: các dòng cũ trùng khớp, chưa ghi đè báo cáo đã commit |
| Quyết định 6 điểm ở tài liệu 12 (target, cách báo cáo chi phí, tiểu cầu, mức chi tiết, mức bù, thời gian để riêng) | Nhóm + thầy | Chưa code target theo chu kỳ trước khi chốt 06/12: dự báo theo ngày hay theo chu kỳ chưa quyết, chờ có đủ dữ liệu. |
| Gửi bệnh viện các câu hỏi ở tài liệu 11, mục 4 (giờ chốt ngày, một dòng là một túi hay nhiều túi, dòng trả ghi thời điểm nào, có giờ từng sự kiện không...) | Nhóm | Câu trả lời có thể đổi contract |
| Quyết định có giữ mã bệnh nhân / mã yêu cầu đã ẩn danh làm cột tùy chọn không (chỉ để nối dòng trả) | Nhóm | Câu hỏi mở ở tài liệu 11, mục 4; chưa code |
| Quyết định hai câu lấy từ phỏng vấn trong tài liệu 11 (mục 1) và 12 (mục 3) | Nhóm | Quyết trước khi push |
| Bạn cùng nhóm làm quiz đầu vào, chốt phân vai 2A/2B | Nhóm | Ghi kết quả vào tài liệu 09, mục 1 |
| Học M5 → M7 → M6 theo tài liệu 09 | Thịnh | Khoảng 20–30 giờ |
| Đồng ý push để CI/CD chạy lần đầu | Nhóm | Hơn 60 commit đang ở máy; CI chỉ chạy khi có trên GitHub. Khóa GitHub trên máy chủ thiếu quyền sửa file GitHub Actions: chạy `gh auth refresh -h github.com -s workflow` hoặc push từ máy cá nhân |
| Xin ảnh trang đầu sổ cấp phát thật và phép chụp sổ; xác nhận sổ có cột nhóm máu không | Nhóm | Bước chép sổ ra CSV (contract 0.3) chỉ làm sau khi có ảnh. Tài liệu 17, mục 6 06/12: có thể xin được nhưng có thể không kịp; chép bằng OCR. |
| Tạo lịch nghỉ lễ Việt Nam `configs/holidays_vn.yaml` | Nhóm / Claude | Mẫu cấu hình dữ liệu thật đã trỏ tới file này; cần đúng ngày nghỉ chính thức từng năm |
| Build lại Docker với cấu hình mặc định mới | Nhóm quyết, Claude làm | Các container đang chạy vẫn dùng cấu hình cũ. 06/12: cấu hình mặc định giờ là `configs/public/ops_zenodo_daily.yaml`; bảng của kho vận hành đã đổi (thêm cột cận dưới, cận trên của khoảng dự báo), nên phải bắt đầu với volume `ops-data` mới, không dùng lại kho cũ |
| Quyết định có tự deploy lên máy chủ không (cần khóa SSH lưu trên GitHub) | Nhóm | Hiện máy chủ tự kéo image: tài liệu 16, mục 3.8 |
| Đồng ý cài PyTorch để thử model huấn luyện sẵn (Chronos) trên Zenodo | Nhóm | Khoảng 1–2 GB; phần thí nghiệm của kế hoạch v4 |
| Quyết định có xóa file PDF sách Chip Huyen khỏi lịch sử git không | Nhóm | Đang được git theo dõi ở `docs/references/`; xóa khỏi lịch sử phải viết lại lịch sử |
| Sửa các tài liệu còn mô tả hệ thống mô phỏng / đặt hàng (tài liệu 08, 10, 16, 17, bản artifact đã chia sẻ; báo cáo 06/12 đã viết lại cùng ngày) | Nhóm quyết, Claude làm | Code đã đổi 06/12 (mục đầu ngày 06/12); tài liệu chưa sửa |
| Tìm căn cứ cho giãn cách train lại 14 ngày và dung sai gate 5% (còn "CHƯA CÓ CĂN CỨ") | Nhóm / Claude | Ngưỡng cảnh báo, lịch train lại, shadow đã có căn cứ trên năm dev 2018 (báo cáo 06/12, mục 5) |
| Thử cách khởi động khác cho lớp hiệu chỉnh khoảng dự báo | Nhóm / Claude | Năm 2019 khoảng tháng 1–2 bị nới quá rộng (báo cáo 06/12, mục 5.5). Không còn năm dev thứ hai để chọn: cần nhóm quyết cách đánh giá |
| Sửa dự báo thấp hơn thực tế khi nhu cầu tăng đều | Nhóm / Claude | Ví dụ dự báo tỷ số so với trung bình 28 ngày thay vì số tuyệt đối; chọn trên năm dev |
| Chọn thêm dữ liệu thật đưa vào pipeline | Nhóm | Ứng viên: chuỗi cấp cứu / thường của Zenodo trong vòng lặp, Ghana (nhu cầu theo tháng, không có giấy phép), bảng tổng hợp theo tháng của bệnh viện (riêng tư) |
