# Dữ liệu bệnh viện: danh sách trường cuối cùng và data contract

> Chốt **file bệnh viện xuất ra phải có dạng gì** trước khi có dữ liệu thật, để code, test và dữ liệu giả cùng theo một định nghĩa (02/12/2026, sửa 03/12/2026; **0.3** ngày 05/12/2026 theo hình dạng sổ viết tay, xem mục 2.5).
> Đầu vào là **nhật ký cấp phát** đã ẩn danh tại nguồn, không phải bảng tổng theo ngày. Số xuất và số trả theo ngày do code tính từ nhật ký. Đây là **đề xuất**, bệnh viện chưa xác nhận.
> Code: [`src/bloodcast/hospital.py`](../../src/bloodcast/hospital.py) (contract + đọc file + gộp theo ngày), [`src/bloodcast/synthetic_hospital.py`](../../src/bloodcast/synthetic_hospital.py) (dữ liệu giả) · Test: [`tests/test_hospital_data.py`](../../tests/test_hospital_data.py), [`tests/test_contract_v03.py`](../../tests/test_contract_v03.py)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–10 không nhắc lại.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Dấu ditto | Ditto mark (`//`) | Ký hiệu viết tay nghĩa là "giống dòng trên". Khi chép sổ phải thay bằng giá trị thật của dòng trên |
| Dữ liệu giả | Synthetic data | Dữ liệu do chương trình sinh ra, có cùng dạng với dữ liệu thật nhưng mọi con số là tự đặt |
| Giờ chốt ngày | Day cutoff | Mốc giờ chia ngày nghiệp vụ, ví dụ 07:00: "ngày 15" = từ 07:00 ngày 15 đến 07:00 ngày 16 |
| Mã ẩn danh | Pseudonym | Mã thay cho mã bệnh nhân hay mã yêu cầu thật, không suy ngược ra người được; vẫn cho biết hai dòng có cùng một người / một yêu cầu |
| Nhật ký cấp phát | Provision log | Bảng ghi từng lần kho máu cấp phát hoặc nhận trả lại một túi / một lần yêu cầu, kèm thời điểm |
| Ô trống khác 0 | | Ô trống nghĩa là "không biết"; số 0 nghĩa là "biết chắc là không có". Không được tự điền 0 vào ô trống |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| OCR | Optical Character Recognition | Phần mềm đọc chữ trong ảnh chụp (ví dụ ảnh trang sổ) và chuyển thành chữ gõ được |
| UTF-8 | | Cách mã hóa chữ trong file để máy đọc đúng tiếng Việt có dấu |

---

## 1. Đối chiếu tài liệu 06 với Bảng 1

Bảng 1 (trong kế hoạch) là một bảng tổng theo ngày: `date, product, ABO/Rh, issued, returned, received_scheduled, received_emergency, closing_stock`. Tài liệu 06 chia trường thành 3 mức ưu tiên.

**Sửa ngày 03/12:** dữ liệu bệnh viện thật ra là nhật ký cấp phát ở mức bệnh nhân, đã ẩn danh tại nguồn. Vì vậy `issued` và `returned` trong bảng dưới là **số do code đếm từ nhật ký** (dòng `ISSUE` và `RETURN`), không phải cột bệnh viện gửi. Nhật ký cấp phát chưa chắc có số nhận về, tồn kho hay số hủy.

| Trường | Tài liệu 06 | Bảng 1 | Đề xuất cuối | Lý do |
|---|---|---|---|---|
| Thời điểm | Mức 1 ("ngày xuất kho") | `date` | `event_time` (ngày + giờ) + khai báo **giờ chốt ngày** | Có giờ thì code tự chia ngày nghiệp vụ; không biết giờ chốt thì không biết đơn đặt máu phủ những giờ nào |
| Loại chế phẩm | Mức 1, tách tiểu cầu gạn tách / pool | Có | `product`, 6 mã cố định | Giữ cách tách tiểu cầu của tài liệu 06 |
| Nhóm máu | Mức 1: ABO + Rh(D) | Một cột "ABO/Rh" | **Hai cột** `abo`, `rh` | Gộp thì mỗi phần mềm ghi một kiểu ("O+", "O Rh+"...), khó kiểm tra |
| Thể tích túi | Mức 1 | Không | Chưa thành cột | Hỏi bệnh viện có trộn túi 250 và 350 ml không (mục 4) |
| Số đơn vị xuất | Mức 1 | Có | Dòng `ISSUE`; mỗi dòng một túi hoặc có cột `quantity` (khai báo) | Phần cốt lõi |
| Số trả lại kho | Mức 2 | Có | `returned`, **bắt buộc** + khai báo ghi vào ngày nào | Theo phỏng vấn, máu dự trù cho phẫu thuật trả về nhiều; thiếu cột này thì target bị sai |
| Số nhận về | Mức 2, một cột | Tách theo lịch / khẩn | **Không có trong contract** | Nhật ký cấp phát chưa chắc có. Nếu bệnh viện xuất riêng được thì làm bảng phụ, contract riêng |
| Tồn cuối ngày | Mức 2 | Có | **Không có trong contract** | Như trên. Thiếu thì phải giả định tồn đầu kỳ khi mô phỏng (tài liệu 12) |
| Số hủy | Mức 2 (kèm lý do) | Không | **Không có trong contract** | Như trên |
| Ngày thiếu / điều động khẩn | Mức 2 | Qua `received_emergency` | Không có | Không suy ra được từ nhật ký cấp phát |
| Mã bệnh nhân / mã yêu cầu đã ẩn danh | Không xin | Không | **Câu hỏi mở**, chưa có trong contract | Chỉ để nối dòng trả với lần cấp phát, không làm feature (mục 4) |
| Số dự trù, số theo khoa | Mức 2 | Không | Bảng phụ, ưu tiên thấp | Khác nguồn trong phần mềm; không cần cho bước đầu |
| Ca mổ, nội trú, sốt xuất huyết, hạn dùng túi | Mức 3 | Không | Bảng phụ, nếu có | Dùng làm feature sau này |
| Khoảng thời gian | Tối thiểu 2 năm | Tối thiểu 12 tháng có Tết | **Tối thiểu 12 tháng liên tục có Tết, xin từ 24 tháng trở lên và mọi năm có** | 12 tháng là mức để còn làm được; 2 năm mới thấy lặp lại theo năm |
| Theo tuần / theo tháng | Theo tuần dùng được, theo tháng quá ít | Thêm "Bảng 2": theo tháng, 5–10 năm | Nhật ký là chính. Theo tháng chỉ để xem dáng theo năm và làm phương án dự phòng | Hai tài liệu không mâu thuẫn: theo tháng không đủ để làm chính, nhưng vẫn có ích |
| Phiếu giấy đối chiếu | Không | Khoảng 10 phiếu | Giữ | Kiểm tra file xuất có khớp sổ gốc không |

**Danh sách cuối cùng cho file chính (một dòng = một lần cấp phát hoặc một lần trả về):**

`event_time, event_type, product, abo, rh` và thêm `quantity` nếu một dòng có thể nhiều túi.

Không có cột nào về bệnh nhân. Số theo ngày (`issued`, `returned`) do code tính ra.

## 2. Data contract (phiên bản 0.2, mở rộng thành 0.3)

Phiên bản 0.1 (bảng tổng theo ngày) bị thay vì sai đầu vào. Mục 2.1–2.4 mô tả 0.2; mục 2.5 là phần 0.3 thêm vào. File 0.2 vẫn đọc được.

### 2.1 Cột

| Cột | Kiểu | Bắt buộc | Ô trống | Quy tắc |
|---|---|---|---|---|
| `event_time` | `YYYY-MM-DD HH:MM` hoặc `YYYY-MM-DD HH:MM:SS`, giờ Việt Nam | Có | Không cho phép | Thiếu giờ (chỉ có ngày) hay dạng khác (ví dụ `15/03/2024 08:00`) bị từ chối |
| `event_type` | `ISSUE` hoặc `RETURN` | Có | Không cho phép | `ISSUE` = kho cấp phát; `RETURN` = túi được trả về kho |
| `product` | Mã | Có | Không cho phép | `RBC` hồng cầu, `WB` máu toàn phần, `FFP` huyết tương tươi đông lạnh, `CRYO` tủa lạnh, `PLT_APH` tiểu cầu gạn tách, `PLT_POOL` tiểu cầu pool |
| `abo` | Mã | Có | Không cho phép | `O`, `A`, `B`, `AB` |
| `rh` | Mã | Có | Không cho phép | `POS`, `NEG` |
| `quantity` | Số nguyên **≥ 1**, đơn vị túi | Chỉ khi `row_unit: quantity` | = không biết | Khi `row_unit: bag` thì **không được** có cột này: mỗi dòng là một túi |

### 2.2 Khai báo đi kèm file (metadata)

Ghi trong file cấu hình, mục `source.metadata`. Thiếu một mục thì code dừng.

| Mục | Giá trị | Vì sao bắt buộc |
|---|---|---|
| `contract_version` | `"0.2"` | Contract đổi thì code cũ không đọc nhầm file mới |
| `day_cutoff_local` | `HH:MM`, giờ Việt Nam | Code dùng mốc này để chia sự kiện vào ngày nghiệp vụ |
| `returns_booked_on` | `return_date` hoặc `issue_date` | Dòng trả ghi thời điểm trả hay thời điểm cấp phát gốc làm số trả theo ngày khác nhau. Target theo chu kỳ cần `return_date` (tài liệu 12) |
| `row_unit` | `bag` hoặc `quantity` | Mỗi dòng là một túi, hay có cột số lượng |
| `coverage_start`, `coverage_end` | `YYYY-MM-DD` (ngày nghiệp vụ) | File phủ đủ khoảng này. Nhờ vậy ngày không có dòng nào được hiểu là 0, không phải "thiếu file" |

### 2.3 Quy tắc

1. **Ô trống khác 0.** Ô `quantity` trống thì số của nhóm máu đó trong ngày đó là "không biết". Tổng của một chế phẩm trong ngày cũng là "không biết" nếu một nhóm máu không biết. *(Sửa ở 0.3)* Ngày "không biết" được tính như **ngày thiếu**: bước kiểm tra dừng pipeline nếu tổng số ngày thiếu vượt `max_missing_days`; trong giới hạn thì ngày đó được điền và **không chấm điểm**. Không bao giờ coi là 0.
2. **Ngày không có sự kiện = 0**, chỉ vì `coverage_start`–`coverage_end` khai báo file phủ đủ. Sự kiện nằm ngoài khoảng đó (tính theo giờ chốt) là lỗi.
3. **Chỉ dựng chuỗi cho nhóm có trong nhật ký.** Chế phẩm × nhóm máu không có dòng nào trong file thì không có chuỗi (không tự tạo chuỗi toàn 0). Trong dữ liệu giả, vài nhóm Rh âm hiếm không có sự kiện nào trong 60 ngày.
4. **Không nhận cột lạ.** File có cột ngoài contract (ví dụ mã bệnh nhân) bị từ chối toàn bộ.
5. **Chỉ cảnh báo, không dừng:** số dòng giống hệt nhau (có thể đúng, ví dụ hai túi cùng phút, nhưng không kiểm được nếu không có mã nối); số trả về cộng dồn vượt số đã xuất (có thể là trả cho túi xuất trước `coverage_start`, hoặc ghi sai).
6. **Định dạng file:** CSV, UTF-8, dòng đầu là tên cột, dấu phẩy. File Excel do người chuyển sang CSV.

Mọi lỗi được gom lại và báo một lần, kèm số dòng ví dụ.

### 2.4 Đường đi của dữ liệu thật

- Người (không phải công cụ AI) đặt file vào `data/raw/`, viết cấu hình tên `configs/hospital*.yaml` và chạy code. Git bỏ qua cả hai.
- Nguồn `hospital_log` không nằm trong danh sách nguồn công khai, nên kết quả **chỉ được ghi vào `data/private_reports/`**; ghi chỗ khác thì code từ chối trước khi đọc dữ liệu.
- Cấu hình phải chọn `measure` (`issued`, `returned` hoặc `net` = xuất − trả). Chưa có mặc định vì target chưa chốt ([tài liệu 12](12-de-xuat-target-chu-ky-dat-mau.md)).

### 2.5 Phiên bản 0.3: theo hình dạng sổ viết tay

Nguồn dữ liệu vận hành đầy đủ duy nhất của bệnh viện là **sổ viết tay** (khoảng 10 năm). Theo phạm vi OCR đã chốt (04/12/2026), sổ chỉ cho được ngày giờ, chế phẩm và số lượng; chưa biết có cột nhóm máu không, và túi trả về rất hiếm. Contract 0.3 vì vậy cho phép thiếu hai phần, nhưng phải **khai báo**:

| Mục metadata mới | Giá trị | Khi `false` |
|---|---|---|
| `has_abo` | `true` / `false` | **Không được** có cột `abo`, `rh`. Chỉ dựng chuỗi theo chế phẩm (`RBC_ALL`...), không có chuỗi theo nhóm máu |
| `has_returns` | `true` / `false` | Cột `event_type` không bắt buộc (mọi dòng là `ISSUE`; có dòng `RETURN` là lỗi). Không cần `returns_booked_on` |

Cột tối thiểu: `event_time`, `product` (và `quantity` nếu `row_unit: quantity`).

Quy tắc thêm: ô còn **dấu ditto** (`//`, nghĩa là "như dòng trên") bị từ chối. Người chép sổ (hoặc bước OCR) phải thay bằng giá trị dòng trên trước khi đưa vào; để nguyên thì không biết đó là số mấy.

## 3. Dữ liệu giả

[`synthetic_hospital.py`](../../src/bloodcast/synthetic_hospital.py) sinh nhật ký đúng contract. **Mọi con số là tự đặt**, không lấy từ bệnh viện nào: số lần cấp phát, số túi mỗi lần (1–3), tỷ lệ nhóm máu, tỷ lệ và thời gian trả về. Thời điểm cấp phát rải ngẫu nhiên trong ngày nghiệp vụ; dòng trả ghi thời điểm trả (2–48 giờ sau). Sinh được cả hai kiểu `row_unit`; có thể chèn ô `quantity` trống (`--blank-rate`).

```bash
.venv/bin/python -m bloodcast.synthetic_hospital --out data/synthetic/hospital_log.csv
.venv/bin/python -m bloodcast.pipeline --config configs/synthetic_hospital.yaml
```

Kết quả chạy thử không nói gì về bệnh viện: chỉ chứng minh đường đi của dữ liệu.

**Thêm ngày 05/12/2026** (chi tiết ở [tài liệu 17](17-nhat-ky-dang-so-cap-phat.md)):
- `--anchor-zenodo`: tổng số túi mỗi ngày lấy từ nhu cầu tiểu cầu **thật** của Zenodo, chỉ phần chia theo chế phẩm, nhóm máu, giờ là giả. File có kèm `.provenance.json` (sha256); nguồn công khai `simulated_log` chỉ nhận file có giấy này.
- `--profile book`: chỉ còn các cột sổ viết tay cho được (contract 0.3, `has_abo` và `has_returns` là `false`).
- `--noise blank=20,dup=5,outside=1,product=1`: cài lỗi chép sổ. Ô trống thành ngày "không biết"; dòng chép hai lần **không phát hiện được** bằng contract (chỉ thấy trong ghi chú số dòng giống hệt); sai năm và đọc sai mã chế phẩm làm contract dừng.

**Test** (33 trường hợp):
- Một nhật ký viết tay: đếm đúng từng ngày theo giờ chốt (06:59 ngày 02 thuộc ngày 01), ngày không có sự kiện là 0, ròng theo ngày có thể âm. Đổi giờ chốt thì số theo ngày đổi đúng.
- Kiểu `bag` và kiểu `quantity` cho cùng số theo ngày.
- Ô `quantity` trống thành "không biết", tổng chế phẩm cũng "không biết", pipeline dừng.
- 14 kiểu vi phạm bị dừng: cột lạ, thiếu cột, `event_type` / chế phẩm / nhóm máu sai hoặc trống, `quantity` bằng 0, âm, thập phân, chữ, thời điểm sai dạng hoặc thiếu giờ, sự kiện ngoài khoảng khai báo. Có cột `quantity` khi khai báo `bag` cũng bị dừng.
- 9 kiểu metadata thiếu hoặc sai bị dừng. Dòng trùng và trả vượt xuất chỉ cảnh báo. Phải chọn `measure`.
- Chạy pipeline vào thư mục riêng tư; ghi ra ngoài bị từ chối.

Bảy kiểm tra ngược (cố tình làm sai code: coi ô trống là 1, điền 0 cho ngày không biết, bỏ giờ chốt, nhận sự kiện ngoài khoảng, nhận cột lạ, nhận `quantity` = 0, bỏ ngày không có sự kiện) đều bị test bắt.

## 4. Câu hỏi mở và điều cần hỏi bệnh viện

| Câu hỏi | Ảnh hưởng nếu trả lời khác giả định |
|---|---|
| **Có giữ mã bệnh nhân / mã yêu cầu đã ẩn danh làm cột tùy chọn không?** Chỉ để nối dòng trả với lần cấp phát gốc, **không dùng làm feature**. | Có thì kiểm được dòng trùng và trả vượt xuất, và đo được thời gian từ cấp phát đến trả. Đổi lại là thêm một cột liên quan đến bệnh nhân vào dữ liệu, dù đã ẩn danh. **Chưa quyết, chưa code**: hiện cột này bị từ chối như mọi cột lạ |
| Mỗi dòng nhật ký là một túi hay một lần yêu cầu nhiều túi? | Khai báo `row_unit`; cả hai kiểu đã hỗ trợ |
| Dòng trả ghi thời điểm trả hay thời điểm cấp phát gốc? | Khai báo `returns_booked_on`; nếu là ngày cấp phát gốc thì target theo chu kỳ mất thứ tự (tài liệu 12) |
| Giờ chốt ngày là mấy giờ? | Đổi giá trị metadata; nếu mỗi giai đoạn một mốc thì phải tách file |
| Phần mềm có ghi giờ của từng sự kiện không, hay chỉ có ngày? | Contract đòi có giờ. Nếu chỉ có ngày thì phải sửa contract (giờ chốt không còn ý nghĩa) |
| Có trộn túi 250 / 350 ml không? | Có thể phải thêm cột thể tích |
| Nhật ký có ghi cả hủy túi, nhận từ trung tâm máu, tồn kho không? Nếu không, có xuất riêng được không? | Không có thì mô phỏng tồn kho phải giả định tồn đầu kỳ và mức bù (tài liệu 12) |
| Phần mềm hiện tại dùng từ ngày nào? | So các ngày trùng giữa hai hệ thống; trước mốc đó cách ghi có thể khác |
| Ngày giao, giờ đặt, thời gian giao, mức bù cho từng chế phẩm và có đổi theo thời gian không? | Cần cho target theo chu kỳ và mô phỏng (tài liệu 12). Không ghi các con số này vào tài liệu công khai |
| Mã chế phẩm trong phần mềm tương ứng với 6 mã ở đây thế nào? Có chế phẩm khác không? | Có thể phải thêm mã |

Code mới chỉ được kiểm tra bằng dữ liệu giả. Chưa biết nhật ký thật của bệnh viện có dạng gần với contract này không.
