# Hướng dẫn vận hành

Tài liệu dành cho người trình bày demo và người trực hệ thống. Cách khởi động demo nằm ở [README](../README.md).

## Trình bày demo

1. Chạy `./demo check` trước buổi trình bày. Mọi mục phải báo đạt.
2. Mở dashboard. **Dự báo ngày** cho thấy dự báo ngày kế tiếp và số thực tế gần nhất. **Cảnh báo vận hành** cho thấy sự cố đang mở và lịch sử cảnh báo.
3. Mở Prefect để xem các lượt `nightly`. Prod bắt đầu từ lịch sử đến 30/09/2018 và tự chạy tiếp, mỗi 5 phút là một ngày. Đổi tốc độ bằng `DEMO_SECONDS_PER_DAY` trong `.env.demo` rồi chạy lại `./demo up`. Giữ dưới 900 giây để `NightlyRunMissing` không báo nhầm.
4. Để xem lại theo ngày, chọn **Demo · Phát lại 2018 → Prod → Phát lại**. Thao tác này chỉ đọc.
5. Để điều khiển trực tiếp, chọn **Dev → Mới nhất** rồi nhập khóa từ `./demo key`. Có thể tiến 1 ngày, 7 ngày hoặc tới sự kiện kế tiếp, đề xuất ứng viên và quay về phiên bản trước.
6. Mở MLflow ở địa chỉ do `./demo check` in ra và chọn **Model training → Experiments**. Thí nghiệm `ops-public-zenodo-prod` lưu các lần train và quyết định của kho Prod, trong đó có lần thay phiên bản ngày 14/05/2018. `zenodo-2018-gates` lưu mọi lần xét quality gate. **Model Registry** cho biết phiên bản đang chạy.
7. Để làm lại phần trình bày trên Dev, dùng **Reset / Mốc kịch bản**. Prod không đổi.

Prod dừng khi hết dữ liệu ngày 31/12/2018, tức khoảng 7,5 giờ ở tốc độ mặc định. `./demo down` dừng đồng hồ và giữ nguyên trạng thái. Để Prod quay lại 30/09/2018, chạy `./demo reset` rồi `./demo up`.

## Vận hành hằng ngày

Mỗi đêm hệ thống nạp số thực, kiểm tra dữ liệu, chấm dự báo cũ, phát hành dự báo mới và cập nhật cảnh báo. Khi đến lịch hoặc có sự cố đủ điều kiện, hệ thống tự xét ứng viên qua quality gate, train, chạy shadow rồi thay hoặc giữ champion. Người trực chỉ cần can thiệp khi có cảnh báo.

| Cảnh báo Prometheus | Ý nghĩa | Việc cần làm |
|---|---|---|
| `ApiDown` | API không trả lời quá 2 phút | Xem log của dịch vụ `api`, rồi khởi động lại dịch vụ |
| `OpsStoreUnreadable` | API không đọc được kho SQLite | Kiểm tra volume và quyền ghi. Kiểm tra bước `bootstrap` đã chạy |
| `NightlyRunMissing` | Chưa ghi nhận đêm mới trong 26 giờ (15 phút ở chế độ demo) | Mở Prefect, xem lượt `nightly` bị lỗi. Lượt chạy sau tự bù những ngày còn thiếu |
| `ForecastScoreTooHigh` | Sai số trung bình vượt ngưỡng | Đối chiếu số thực trước. Nếu dữ liệu đúng, xem quyết định gần nhất của gate và cân nhắc quay về phiên bản trước |

Prometheus chỉ hiển thị cảnh báo. Hệ thống chưa gửi email hay tin nhắn.

## Quay về model trước, tạm dừng, bật lại

Trong demo, nút quay về phiên bản trước nằm ở bảng điều khiển Dev. Khi vận hành thật, dùng dòng lệnh:

```bash
python -m bloodcast.flows rollback --config CONFIG --reason "sai số tăng sau khi thay model" --by "tên người trực"
python -m bloodcast.flows pause    --config CONFIG --reason "đang kiểm tra dữ liệu nguồn" --by "tên người trực"
python -m bloodcast.flows resume   --config CONFIG --by "tên người trực"
```

Trên bản chạy bằng Docker, đặt `docker compose exec scheduler` trước lệnh. Các thao tác này cũng có trong Prefect dưới tên `rollback`, `pause` và `resume`.

- **Quay về** đưa lại champion ngay trước đó, dừng shadow đang chạy, tính lại hiệu chỉnh khoảng và **tạm dừng tự động**. Có hiệu lực từ dự báo kế tiếp. Dự báo đã phát hành được giữ nguyên.
- **Tạm dừng** ngừng train lại và thay model. Dự báo và giám sát vẫn chạy mỗi đêm.
- **Bật lại** cho phép tự động hoạt động từ đêm kế tiếp. Sự cố đã mở trong lúc tạm dừng không tự kích hoạt lượt xét sau khi bật lại. Nếu cần, chạy lệnh `challenger`.

Lý do và người thực hiện được lưu trong nhật ký sự kiện. Không sửa alias trực tiếp trên MLflow. SQLite quyết định model đang chạy, còn alias được đồng bộ lại từ SQLite.

## Lưu giữ trace

Lượt train và đánh giá giữ trace lâu dài. Trace dự báo chỉ lấy mẫu 5% và được xóa sau 30 ngày bởi tác vụ Prefect `trace-retention`, chạy lúc 03:30 mỗi ngày. Để xóa thủ công, chạy lệnh sau. Bỏ `--apply` để xem trước.

```bash
.venv/bin/python tools/prune_inference_traces.py \
  --tracking-uri http://127.0.0.1:5000 --experiment TEN_THI_NGHIEM-inference --apply
```

## Triển khai với nguồn dữ liệu khác

```bash
cp .env.example .env            # đặt GRAFANA_ADMIN_PASSWORD
docker compose up -d --build
```

Đặt `OPS_CONFIG` tới cấu hình nguồn và `OPS_MODE=live` để chạy theo lịch hằng đêm. Mặc định, cấu hình mẫu phát lại dữ liệu Zenodo. Các cổng chỉ mở trên `127.0.0.1`: dashboard 8501, API 8000, MLflow 5000, Prefect 4200, Grafana 3300, Prometheus 9090. Đổi cổng bằng các biến `*_PORT` trong `.env`.

Với dữ liệu bệnh viện, dùng `configs/hospital*.yaml` và kho MLflow cục bộ. Code từ chối ghi kết quả ra ngoài `data/private_reports/` và từ chối máy chủ MLflow từ xa.
