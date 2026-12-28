# G14. Đối chiếu toàn bộ nội dung sau khi khôi phục

**Câu hỏi.** Trên bản sao có một lần sửa số liệu mô phỏng, khôi phục
vào nơi trống giữ được những gì ngoài dự báo tiếp theo?

**Kết luận.** Trong hai phép thử có lần sửa mô phỏng, không phát hiện
dòng bị mất, thêm, đổi giá trị hay tệp thường bị mất, thêm, đổi tên hoặc
đổi nội dung trong phạm vi sao lưu. Hai phép thử dùng chung lịch sử nên không độc lập.

## Cách làm

[Giao thức](giao-thuc-bo-sung-D.md) khóa ở
`a77a70977139c1c0a70e502c307a04d8eac0092d`, trên mã `f3d6b13`.
Phạm vi thu hẹp theo yêu cầu của chủ đề tài ở `17d202f`. Trước khi đo, phát lại A, S1,
S2, B, C cho cả 2018 và 2019 trên dự báo cuốn chiếu đã lưu và kiểm tra
mã băm. Khớp mô hình và lịch của cả mười trường hợp, sai lệch tuyệt đối
lớn nhất của dự báo là $2{,}84 \times 10^{-14}$, dưới ngưỡng $10^{-8}$.
Cả hai năm đều có 365 ngày dự báo. Không chấm ngày thiếu 01/03/2019.
Năm 2018 dùng để chọn, năm 2019 đã xem. Đây là đối chiếu tất cả
phần tử của một bản lưu, không kiểm định chênh lệch trung bình.

[O2](ket-qua-kiem-tra-do-ben.md) đã đo thời gian lấy lại dự báo.
G14 dùng lịch sử của O2 đến hết 30/11/2019, cách C trên tiểu cầu
Zenodo 14651033. Bản gốc đã có một dòng ghi “chưa biết” cho 01/03.
Trên mỗi bản riêng, chương trình thêm một lần sửa **mô phỏng** cho
30/11 qua `entry.save`, có lý do, số cũ và phiên bản DVC. Bản sửa
mô phỏng dành cho 01/12, chưa chạy đêm đó.

1. **Demo, có nhập mô phỏng.** Bốn phần như [lệnh sao lưu](van-hanh.md)
   gồm kho vận hành, MLflow Production, MLflow Dev và Prefect. Tạo kho
   Dev, bản khởi đầu Dev và một lượt Prefect thật bằng cách chạy
   `init_demo_env` tới 01/01/2018 trong một luồng cục bộ. Sau khi dừng
   ghi, gọi `create_backup` rồi `restore_backup` vào bốn thư mục trống.
2. **PostgreSQL, có nhập mô phỏng và kho đối tượng mô phỏng.** Dùng
   PostgreSQL 18 cục bộ, hai cơ sở dữ liệu mới, hai thư mục thay cho hai
   kho S3 và hai thư mục phiên bản riêng. Nạp lịch sử vào bên nguồn, sửa
   mô phỏng rồi gọi `cloud.save`. Chỉ đưa tệp tar vừa tạo cho `cloud.load`
   bên đích. Đối chiếu PostgreSQL với PostgreSQL. Kho phiên bản nguồn
   tính cả đối tượng đã lưu và phiên bản bền vừa tạo trên máy ghi.
   Không gọi AWS.
3. **Cả hai mẫu có nhập mô phỏng.** Trước sao lưu và ngay sau khôi phục,
   liệt kê độc lập hai phía. So tên bảng, tên và kiểu từng cột, số dòng
   và danh sách đã sắp thứ tự của SHA-256 từng bộ giá trị đọc từ SQL,
   giữ cả NULL, dòng lặp và mã dòng vận hành. SQLite được đọc ở chế độ
   chỉ đọc, kể cả giao dịch đã chốt còn trong WAL. Với tệp thường, so
   đường dẫn tương đối và SHA-256 từng tệp. Tệp SQLite so nội dung
   logic vì thao tác chụp có thể thay đổi cách xếp các trang. Đối chiếu
   thêm liên kết từ hồ sơ tới mô hình, phiên bản, công thức và truy vết.

## Kết quả

**Bảng 1. Hai bản có nhập mô phỏng, số ở nguồn bằng số ở đích.** Số
tệp thường không gồm cơ sở dữ liệu. Các cột sai khác tính cả hai chiều.

| Bản có nhập mô phỏng | Bảng | Bảng có dòng | Dòng | Tệp thường | Dòng khác | Tệp khác |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Demo, 9 tệp SQLite | 223 | 84 | 43.947 | 2.046 | 0 | 0 |
| PostgreSQL, kho đối tượng mô phỏng | 86 | 39 | 40.858 | 1.959 | 0 | 0 |

**Bảng 2. Chi tiết hai bản có nhập mô phỏng.** Mỗi ô ghi số bảng / số
dòng đã đối chiếu. Dấu gạch ngang chỉ phần ngoài phạm vi.

| Phần | Demo có nhập mô phỏng | PostgreSQL có nhập và kho đối tượng mô phỏng |
| --- | ---: | ---: |
| Vận hành Production | 12 / 3.890 | 12 / 3.890 |
| Nhật ký nhập, đọc, phục hồi | 4 / 339 | 3 / 338 |
| MLflow Production | 71 / 36.630 | 71 / 36.630 |
| Kho Dev và bản khởi đầu Dev | 24 / 2.293 | – |
| MLflow Dev | 71 / 262 | – |
| Prefect | 37 / 166 | – |
| Hai cơ sở dữ liệu tạm của DVC | 4 / 367 | – |

Trong mỗi mẫu có nhập mô phỏng, 335 lượt chạy đêm gồm 334 lượt thành công
và 1 lượt lỗi. Nhật ký của mỗi mẫu có nhập mô phỏng gồm 2 dòng nhập,
335 dòng đọc và 1 dòng phục hồi. SQLite có thêm một dòng `sqlite_sequence`.
Bản demo có nhập mô phỏng giữ cả 3 lượt MLflow Dev, một phiên bản
mô hình Dev với 66 tệp trong thư mục mô hình và một lượt Prefect.

**Bảng 3. Các liên kết Production trên mỗi bản có nhập mô phỏng.**
Số đếm tính riêng cho từng đường sao lưu.

| Kiểm tra trên mẫu có nhập mô phỏng | Trước | Sau |
| --- | ---: | ---: |
| Phiên bản có lượt huấn luyện, MLmodel và python_model.pkl | 6/6 | 6/6 |
| Dự báo trỏ tới phiên bản và mã truy vết có thật | 372/372 | 372/372 |
| Mã truy vết có đúng một bản ghi suy luận thành công trong cơ sở dữ liệu | 372/372 | 372/372 |
| Mã truy vết có thêm tệp traces.json riêng | 136/372 | 136/372 |
| Đêm có đúng tệp DVC, công thức và tham số tương ứng trong lượt MLflow | 334/334 | 334/334 |
| Dòng nhập có đúng tệp DVC | 2/2 | 2/2 |

Trong cả hai mẫu có nhập mô phỏng, 371 lượt MLflow Production và
1.286 tệp đi kèm được giữ nguyên, gồm 390 tệp trong các thư mục mô hình,
136 tệp truy vết và 760 tệp khác. Cả 372 mã truy vết trong mẫu có nhập
mô phỏng đều ghi `mlflow.trace.spansLocation=TRACKING_STORE`.
Có 236 mã trong mẫu có nhập mô phỏng vốn không có tệp JSON riêng
ở nguồn. Chỉ đếm tệp JSON sẽ bỏ sót dấu vết nằm trong bảng `spans`.
Không suy từ mẫu này ra nguyên nhân của lần thiếu tệp sau đêm khác ở O2.

**Câu có thể dùng.** “Khi dừng ghi và khôi phục vào nơi trống, trên
lịch sử 334 đêm có thêm một lần sửa số liệu mô phỏng, nhóm đối chiếu
khớp 43.947 dòng và 2.046 tệp thường của bản demo, 40.858 dòng và
1.959 tệp thường của bản PostgreSQL dùng kho đối tượng mô phỏng.”

## Phần không có trong bản sao và giới hạn

- **Demo có nhập mô phỏng** giữ thư mục phiên bản trong kho vận hành,
  gồm 334 đối tượng DVC riêng biệt và 334 công thức. Tệp CSV gốc
  gắn ngoài bốn phần không nằm trong bản sao. Tệp phụ SQLite có
  đuôi `-wal`, `-shm`, `-journal` và vùng tạm `.restore-*` ở gốc
  mỗi phần không được chép riêng.
- **PostgreSQL có nhập và kho đối tượng mô phỏng** giữ cả tệp nguồn,
  MLflow Production, các bảng vận hành và nhập, 334 đối tượng DVC,
  334 công thức cùng 4 tệp phụ trợ bền của thư mục phiên bản. Nhật ký
  đi cùng các bảng, không có bản thứ hai trong kho phiên bản. Không
  mang theo khóa đêm, thư mục tạm DVC, các bản sao lưu trước, kho Dev,
  MLflow Dev, Prefect hay vai trò và quyền của máy chủ PostgreSQL.
- **Cả hai bản có nhập mô phỏng** không đóng gói kho Git, image,
  tệp môi trường, cấu hình triển khai bên ngoài, dữ liệu Prometheus,
  volume Grafana hay nhật ký container. Mô hình có thể chứa mã và
  bản ghi cấu hình riêng. Cần cấp lại môi trường và đường dẫn khi
  chuyển máy. Với MLflow Dev cục bộ chỉ so tệp theo đường dẫn trong
  thư mục artifact, không kiểm tra máy chủ mới tự đổi đường dẫn tuyệt đối.
- Với hai bản có nhập mô phỏng, các bảng rỗng như `gate_evidence` chỉ
  kiểm tra được sự hiện diện và cột. Không thử tranh chấp lúc ghi,
  khởi động lại dịch vụ, giao diện, chỉ mục, quyền tệp, số tiếp theo
  của sequence PostgreSQL, nạp mô hình để suy luận hay thời gian phục hồi.
  Phép thử demo gọi hàm lõi, không chạy lớp điều phối Docker của `./demo`.
  Phép thử PostgreSQL dùng thư mục cục bộ thay S3, không kiểm tra mạng,
  chính sách lưu giữ hoặc khôi phục theo thời điểm của RDS.

## Tệp và cách chạy

Một tác nhân phần mềm độc lập đã tính lại số bảng, số dòng, số tệp và
các liên kết của hai mẫu có nhập mô phỏng từ danh mục trước và sau
khôi phục. Các số đếm của hai mẫu có nhập mô phỏng đều khớp.

Trong `reports/thesis_study/gaps/D/`, `agreement.csv` lưu phép phát lại.
Với mỗi bản có nhập mô phỏng, `g14_demo_*.csv` và `g14_postgres_*.csv`
gồm `tables` (từng bảng), `files` (từng nhóm đường dẫn và nội dung)
và `links` (liên kết). Mã băm của nhóm được tính trên danh sách đã
sắp xếp. Dòng mới có thời gian và mã lượt riêng nên so nguồn với đích
trong một lần chạy, không đòi hai lần chạy cho cùng mã băm.

Dùng Python 3.12 với thư viện đã khóa, Docker cho PostgreSQL, tệp
Zenodo theo [hướng dẫn](tai-lap.md). Bỏ các biến trỏ tới hệ thống đang
chạy. Trước khi chạy, dùng `export` đặt năm biến sau bằng đường dẫn
tuyệt đối. Lịch sử O2 chưa phát hành công khai. Chỉ với kho mã không
thể chạy lại đúng mẫu này.

- `REFERENCES` chứa `R2018_paid/daily_scores.csv` và `R2019/P/daily_scores.csv`.
- `CACHE` là thư mục cha của `forecasts/` trong bộ nhớ đệm cuốn chiếu
  hoặc thư mục mới để tính lại.
- `SCRATCH` là thư mục làm việc riêng, có sẵn và trống khi chạy lần đầu.
  Khi chạy lại, chương trình dùng lại nguồn demo đã tạo trong đó.
- `O2_ARCHIVE` là tệp tar O2 có SHA-256
  `f4d99ccef4f7a4271bcc19832442db77155a639fa097aead0d3cc7902cd40906`.
- `HISTORY` là thư mục đã giải nén tệp này, có `MANIFEST.json` ở gốc.

```bash
set -e
export PYTHONPATH="$PWD/src:$PWD/tools" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python tools/gaps_d.py
python tools/gaps_d_restore.py demo
python tools/gaps_d_restore.py postgres
```
