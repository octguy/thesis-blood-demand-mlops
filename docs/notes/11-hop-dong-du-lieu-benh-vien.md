# Dữ liệu bệnh viện: danh sách trường cuối cùng và data contract

> Chốt **file bệnh viện xuất ra phải có dạng gì** trước khi có dữ liệu thật, để code, test và dữ liệu giả cùng theo một định nghĩa (02/12/2026).
> Đối chiếu [tài liệu 06](06-danh-sach-du-lieu-can-xin.md) với bảng dữ liệu đề xuất trong kế hoạch ("Bảng 1"). Đây là **đề xuất**, bệnh viện chưa xác nhận.
> Code: [`src/bloodcast/hospital.py`](../../src/bloodcast/hospital.py) (contract + đọc file), [`src/bloodcast/synthetic_hospital.py`](../../src/bloodcast/synthetic_hospital.py) (dữ liệu giả) · Test: [`tests/test_hospital_data.py`](../../tests/test_hospital_data.py)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–10 không nhắc lại.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Dữ liệu giả | Synthetic data | Dữ liệu do chương trình sinh ra, có cùng dạng với dữ liệu thật nhưng mọi con số là tự đặt |
| Giờ chốt ngày | Day cutoff | Mốc giờ chia ngày nghiệp vụ, ví dụ 07:00: "ngày 15" = từ 07:00 ngày 15 đến 07:00 ngày 16 |
| Khóa | Key | Bộ cột xác định duy nhất một dòng; ở đây là ngày + chế phẩm + nhóm ABO + nhóm Rh |
| Ô trống khác 0 | | Ô trống nghĩa là "không biết"; số 0 nghĩa là "biết chắc là không có". Không được tự điền 0 vào ô trống |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| UTF-8 | | Cách mã hóa chữ trong file để máy đọc đúng tiếng Việt có dấu |

---

## 1. Đối chiếu tài liệu 06 với Bảng 1

Bảng 1 (trong kế hoạch) là một bảng tổng theo ngày: `date, product, ABO/Rh, issued, returned, received_scheduled, received_emergency, closing_stock`. Tài liệu 06 chia trường thành 3 mức ưu tiên.

| Trường | Tài liệu 06 | Bảng 1 | Đề xuất cuối | Lý do |
|---|---|---|---|---|
| Ngày | Mức 1 ("ngày xuất kho") | Có | `date` + khai báo **giờ chốt ngày** | Không biết giờ chốt thì không biết đơn đặt máu phủ những giờ nào |
| Loại chế phẩm | Mức 1, tách tiểu cầu gạn tách / pool | Có | `product`, 6 mã cố định | Giữ cách tách tiểu cầu của tài liệu 06 |
| Nhóm máu | Mức 1: ABO + Rh(D) | Một cột "ABO/Rh" | **Hai cột** `abo`, `rh` | Gộp thì mỗi phần mềm ghi một kiểu ("O+", "O Rh+"...), khó kiểm tra |
| Thể tích túi | Mức 1 | Không | Khai báo đơn vị đếm (`bag`), **chưa** thành cột | Tổng theo ngày không có một thể tích duy nhất. Hỏi bệnh viện có trộn túi 250 và 350 ml không (mục 4) |
| Số đơn vị xuất | Mức 1 | Có | `issued`, **bắt buộc** | Phần cốt lõi |
| Số trả lại kho | Mức 2 | Có | `returned`, **bắt buộc** + khai báo ghi vào ngày nào | Theo phỏng vấn, máu dự trù cho phẫu thuật trả về nhiều; thiếu cột này thì target bị sai |
| Số nhận về | Mức 2, một cột | Tách theo lịch / khẩn | `received_scheduled`, `received_emergency` | Cần để dựng lại cách đặt hiện tại và đếm số lần lấy khẩn |
| Tồn cuối ngày | Mức 2 | Có | `closing_stock` | Cần cho mô phỏng tồn kho; dùng để kiểm tra cân bằng sổ sách |
| Số hủy | Mức 2 (kèm lý do) | Không | `discarded` (chỉ số lượng) | Cần để cân bằng tồn kho. Lý do hủy để sang bảng phụ, ưu tiên thấp |
| Ngày thiếu / điều động khẩn | Mức 2 | Qua `received_emergency` | Không thêm cột | Suy ra từ `received_emergency > 0` |
| Số dự trù, số theo khoa | Mức 2 | Không | Bảng phụ, ưu tiên thấp | Khác nguồn trong phần mềm; không cần cho bước đầu |
| Ca mổ, nội trú, sốt xuất huyết, hạn dùng túi | Mức 3 | Không | Bảng phụ, nếu có | Dùng làm feature sau này |
| Khoảng thời gian | Tối thiểu 2 năm | Tối thiểu 12 tháng có Tết | **Tối thiểu 12 tháng liên tục có Tết, xin từ 24 tháng trở lên và mọi năm có** | 12 tháng là mức để còn làm được; 2 năm mới thấy lặp lại theo năm |
| Theo tuần / theo tháng | Theo tuần dùng được, theo tháng quá ít | Thêm "Bảng 2": theo tháng, 5–10 năm | Theo ngày là chính. Theo tháng chỉ để xem dáng theo năm và làm phương án dự phòng | Hai tài liệu không mâu thuẫn: theo tháng không đủ để làm chính, nhưng vẫn có ích |
| Phiếu giấy đối chiếu | Không | Khoảng 10 phiếu | Giữ | Kiểm tra file xuất có khớp sổ gốc không |

**Danh sách cuối cùng cho file chính (một dòng = ngày × chế phẩm × ABO × Rh):**

`date, product, abo, rh, issued, returned, received_scheduled, received_emergency, discarded, closing_stock`

Bắt buộc: 4 cột khóa + `issued`, `returned`. Bốn cột còn lại rất nên có; thiếu thì vẫn đọc được nhưng không mô phỏng được tồn kho.

## 2. Data contract (phiên bản 0.1)

### 2.1 Cột

| Cột | Kiểu | Đơn vị | Bắt buộc | Ô trống | Quy tắc |
|---|---|---|---|---|---|
| `date` | Ngày `YYYY-MM-DD` | Ngày nghiệp vụ theo giờ chốt | Có | Không cho phép | Định dạng khác (ví dụ `15/03/2024`) bị từ chối, vì `03/04` có thể là 3/4 hoặc 4/3 |
| `product` | Mã | | Có | Không cho phép | `RBC` hồng cầu, `WB` máu toàn phần, `FFP` huyết tương tươi đông lạnh, `CRYO` tủa lạnh, `PLT_APH` tiểu cầu gạn tách, `PLT_POOL` tiểu cầu pool |
| `abo` | Mã | | Có | Không cho phép | `O`, `A`, `B`, `AB` |
| `rh` | Mã | | Có | Không cho phép | `POS`, `NEG` |
| `issued` | Số nguyên ≥ 0 | Túi | Có | = không biết | Số túi xuất khỏi kho trong ngày |
| `returned` | Số nguyên ≥ 0 | Túi | Có | = không biết | Số túi trả về kho; ghi vào ngày nào thì khai báo trong metadata |
| `received_scheduled` | Số nguyên ≥ 0 | Túi | Không | = không biết | Nhận từ trung tâm máu theo lịch |
| `received_emergency` | Số nguyên ≥ 0 | Túi | Không | = không biết | Nhận ngoài lịch (lấy khẩn) |
| `discarded` | Số nguyên ≥ 0 | Túi | Không | = không biết | Hủy (hết hạn, vỡ túi...) |
| `closing_stock` | Số nguyên ≥ 0 | Túi | Không | = không biết | Tồn tại thời điểm chốt ngày |

### 2.2 Khai báo đi kèm file (metadata)

Ghi trong file cấu hình, mục `source.metadata`. Thiếu một mục thì code dừng.

| Mục | Giá trị | Vì sao bắt buộc |
|---|---|---|
| `contract_version` | `"0.1"` | Contract đổi thì code cũ không đọc nhầm file mới |
| `day_cutoff_local` | `HH:MM`, giờ Việt Nam | Đơn đặt máu phải phủ đúng khoảng giờ; ca đêm thuộc ngày nào phụ thuộc mốc này |
| `returns_booked_on` | `return_date` hoặc `issue_date` | Ghi vào ngày trả hay ghi ngược về ngày xuất làm target theo ngày khác nhau |
| `count_unit` | `bag` | Hiện chỉ hỗ trợ đếm theo túi |

### 2.3 Quy tắc cho cả file

1. **Ô trống khác 0.** Ô trống được giữ là "không biết". Bước kiểm tra dữ liệu sẽ dừng pipeline thay vì coi là 0. Tổng của một chế phẩm trong ngày cũng là "không biết" nếu một nhóm máu bị trống.
2. **Đủ dòng.** Mỗi tổ hợp chế phẩm × nhóm máu có mặt trong file phải có đủ mọi ngày. Ngày không có hoạt động ghi 0. **Thiếu dòng là lỗi**, vì không phân biệt được "không xuất" với "quên xuất file".
3. **Chỉ số nguyên ≥ 0.** `NA`, `-`, `1.5`, `-1` đều bị từ chối; muốn ghi "không biết" thì để trống.
4. **Không nhận cột lạ.** File có cột ngoài contract (ví dụ mã bệnh nhân) bị từ chối toàn bộ.
5. **Không trùng khóa.**
6. **Cân bằng tồn kho** chỉ cảnh báo, không dừng: tồn cuối hôm nay = tồn cuối hôm qua + nhận theo lịch + nhận khẩn + trả về − xuất − hủy. Lệch nghĩa là cách ghi sổ khác giả định này, cần hỏi lại.
7. **Định dạng file:** CSV, UTF-8, dòng đầu là tên cột, dấu phẩy. File Excel do người chuyển sang CSV.

Mọi lỗi được gom lại và báo một lần, kèm số dòng ví dụ.

### 2.4 Đường đi của dữ liệu thật

- Người (không phải công cụ AI) đặt file vào `data/raw/`, viết cấu hình tên `configs/hospital*.yaml` và chạy code. Git bỏ qua cả hai.
- Nguồn `hospital_daily` không nằm trong danh sách nguồn công khai, nên kết quả **chỉ được ghi vào `data/private_reports/`**; ghi chỗ khác thì code từ chối trước khi đọc dữ liệu.
- Cấu hình phải chọn `measure` (`issued`, `returned` hoặc `net` = xuất − trả). Chưa có mặc định vì target chưa chốt ([tài liệu 12](12-de-xuat-target-chu-ky-dat-mau.md)).

## 3. Dữ liệu giả

[`synthetic_hospital.py`](../../src/bloodcast/synthetic_hospital.py) sinh file đúng contract. **Mọi con số là tự đặt**, không lấy từ bệnh viện nào: lượng xuất trung bình mỗi chế phẩm, tỷ lệ nhóm máu, tỷ lệ trả về, lịch giao, mức bù cố định. Nhập theo lịch bù tồn lên một mức cố định vào các ngày giao; thiếu thì lấy khẩn; tiểu cầu không giữ tồn. Cân bằng tồn kho luôn đúng. Có thể chèn ô trống ngẫu nhiên (`--blank-rate`).

```bash
.venv/bin/python -m bloodcast.synthetic_hospital --out data/synthetic/hospital_daily.csv
.venv/bin/python -m bloodcast.pipeline --config configs/synthetic_hospital.yaml
```

Lần chạy thử (02/12/2026): 35.040 dòng, 48 tổ hợp, 2024-01-01 → 2025-12-30; contract đạt, cân bằng tồn kho lệch 0 dòng; pipeline chạy hết với 3 baseline, kết quả nằm trong `data/private_reports/synthetic-hospital/`. Kết quả này **không nói gì về bệnh viện**: chỉ chứng minh đường đi của dữ liệu.

**Test** (20 trường hợp): dữ liệu giả đạt contract; ô trống khác 0 và pipeline dừng khi có ô trống; 10 kiểu vi phạm (cột lạ, thiếu cột, mã sai, số âm, số thập phân, chữ, ngày sai dạng, trùng khóa, thiếu dòng) đều bị dừng; thiếu hoặc sai metadata bị dừng; lệch tồn kho chỉ cảnh báo; `net` có thể âm; chạy pipeline vào thư mục riêng tư và bị từ chối khi ghi ra ngoài. Ba kiểm tra ngược: cố tình làm code coi ô trống là 0, cho thiếu dòng, nhận cột lạ, thì test đều báo sai.

## 4. Chưa chắc chắn, cần hỏi bệnh viện

| Câu hỏi | Ảnh hưởng nếu trả lời khác giả định |
|---|---|
| Giờ chốt ngày là mấy giờ? | Đổi giá trị metadata; nếu mỗi giai đoạn một mốc thì phải tách file |
| Trả về ghi vào ngày trả hay ngày xuất? | Đổi metadata; ảnh hưởng target `net` theo ngày |
| Có trộn túi 250 / 350 ml không? Xuất file theo túi hay theo đơn vị quy đổi? | Có thể phải thêm cột thể tích vào khóa (contract 0.2) |
| Phần mềm ghi "không có" là 0 hay để trống? | Nếu để trống nghĩa là 0 thì phải có xác nhận bằng văn bản rồi mới quy đổi, không tự đoán |
| Phần mềm hiện tại dùng từ ngày nào? | So các ngày trùng giữa hai hệ thống; trước mốc đó cách ghi có thể khác |
| Có tách được nhận theo lịch và nhận khẩn không? Tồn cuối ngày lấy lúc nào? | Thiếu thì không dựng lại được cách đặt hiện tại |
| Ngày giao, giờ đặt, thời gian giao, mức bù cho từng chế phẩm và có đổi theo thời gian không? | Cần cho target theo chu kỳ và mô phỏng (tài liệu 12). Không ghi các con số này vào tài liệu công khai |
| Mã chế phẩm trong phần mềm tương ứng với 6 mã ở đây thế nào? Có chế phẩm khác không? | Có thể phải thêm mã |

Code mới chỉ được kiểm tra bằng dữ liệu giả. Chưa biết file thật của bệnh viện có dạng gần với contract này không.
