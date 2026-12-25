# Tìm gì ở đâu trong MLflow

MLflow ở đây là bàn làm việc của kỹ sư: nơi giữ bằng chứng cho từng lựa chọn của mô hình. Nhân viên bệnh viện không cần mở nó; họ dùng trang dự báo và Grafana.

## Bắt đầu

1. Mở MLflow, bấm **Experiments**, chọn **0. Bắt đầu ở đây**.
2. Nếu thấy màn hình "Send your first trace", bấm **Model training** ở góc trên bên trái. MLflow mở như vậy với mọi thí nghiệm và không cho lưu cách mở khác.
3. Bấm mũi tên ở cuối dòng mô tả. Trang này nói hệ thống đã chọn gì, chắc đến đâu, và có đường dẫn đến từng trang bên dưới.

| Muốn biết | Mở |
|---|---|
| Mỗi mô hình dùng biến nào | `thesis-v2-1-predictors` |
| Vì sao bắt đầu bằng mô hình đó | `thesis-v2-2-models` |
| Bao lâu huấn luyện lại một lần | `thesis-v2-3-cadence` |
| Khi nào cảnh báo, khi nào thay mô hình | `thesis-v2-4-thresholds` |
| Căn cứ của các con số còn lại | `thesis-v2-basis` |
| Cả hệ thống có hơn không, khi dữ liệu có lỗi thì sao | `6. Chính sách và lỗi 2018` |
| Kết quả thử cuối | `7. Thử cuối 2019` (chỉ có sau khi nhập kết quả 2019) |

Mỗi trang 1 đến 5 có hai khung nhìn, mở bằng đường dẫn trong mô tả hoặc nút Views ở góc trên bên phải:

- **Chỉ quyết định**: mỗi câu hỏi một dòng, có giá trị được chọn. Chỉ hiện các quyết định đã xong và còn hiệu lực (thẻ `thesis.accepted`). Bảng cắt ngắn cột Description; bấm vào tên lượt để đọc cả câu trả lời.
- **Mọi lượt thử, sai số thấp trước**: chỉ so các lượt trong cùng một phép thử và cùng một năm.

Trang 6 và 7 được nhập từ thư mục kết quả. Giờ của lượt chạy ở đó là giờ nhập. Ngày chạy thật nằm ở thẻ `study_started`.

## Kho lưu trữ

33 thí nghiệm của các thiết kế cũ đã được cất, không bị xóa. Trong **0. Bắt đầu ở đây**, mở lượt **2 · Kho lưu trữ**: mỗi thí nghiệm có một dòng giải thích và một đường dẫn. Danh sách Experiments không hiện chúng, chỉ đường dẫn mở được.

Mang một thí nghiệm trở lại (`NHAT_KY` là tệp `.undo.json` được ghi khi sắp xếp):

```bash
.venv/bin/python tools/organize_mlflow.py --tracking-uri URI --undo NHAT_KY --only zenodo-2018-policies           # xem trước
.venv/bin/python tools/organize_mlflow.py --tracking-uri URI --undo NHAT_KY --only zenodo-2018-policies --apply   # làm
```

Nên dùng cách này thay cho lệnh `mlflow experiments restore`: lệnh đó mang về cả những lượt đã bị xóa riêng từ trước.

Hai việc cần mang thí nghiệm cũ trở lại trước:

- Chạy lại môi trường Dev bằng `configs/public/ops_zenodo_dev2018.yaml` cần ba thí nghiệm `ops-public-zenodo-dev2018`, `-inference` và `-evaluations`. MLflow không ghi được vào thí nghiệm đã cất.
- `tools/check_demo.py` tìm `zenodo-2018-policies` và `zenodo-2018-selection`.

`Default` cũng được cất. Vì vậy một lệnh ghi vào MLflow mà quên chọn thí nghiệm sẽ báo lỗi, thay vì lặng lẽ ghi vào `Default`. Các mô hình đã đăng ký vẫn tải được bình thường.

## Sắp xếp và hoàn tác

Công cụ chỉ in kế hoạch cho đến khi có `--apply`. Nó chỉ nhận địa chỉ bàn làm việc `http://127.0.0.1:15001`, hoặc `sqlite:///TỆP` khi thử trên một bản sao. Mọi địa chỉ khác đều bị từ chối.

**`--apply` chỉ chạy sau lần thử năm 2019.** Phải có thẻ Git `prod2019-protocol-v2` và thư mục đã đóng dấu của phần so chính sách năm 2019, làm từ đúng commit có thẻ đó. Đưa thư mục này vào bằng `--policy-study`.

Ngay trước khi làm, sao lưu cơ sở dữ liệu:

```bash
sha256sum BAN_SAO.db > BAN_SAO.sha256
.venv/bin/python tools/organize_mlflow.py --tracking-uri http://127.0.0.1:15001 \
  --policy-study CHINH_SACH_2019 --fault-study LOI_2019 --policy-study CHINH_SACH_2018 --fault-study LOI_2018 \
  --apply --backup-record BAN_SAO.sha256
```

- Bản sao phải được làm trong vòng một giờ, là một tệp riêng (không phải liên kết cứng) và giống hệt kho hiện tại. Nếu ai đó ghi thêm vào MLflow sau khi sao lưu thì phải sao lưu lại.
- Một thư mục kết quả chỉ được nhận khi dữ liệu của nó là tệp công khai và chính công cụ đã tạo ra nó làm lại được mọi bảng, giống đến từng byte. Phần lỗi phải đi cùng phần chính sách mà nó dựa vào.
- Chỉ các bảng có tên trong công cụ, `study.yaml` và `seal.json` được đưa vào MLflow.

Hoàn tác tất cả: `--undo BAN_SAO.sha256.undo.json --apply`. Nhãn và mô tả cũ được trả lại, thí nghiệm cũ được mang về, còn các trang do công cụ tạo thì được cất đi. Nếu bị ngắt giữa chừng, chạy lại đúng lệnh đó. Nhật ký chỉ dùng được cho kho mà nó được ghi.

Nếu ai đó đã sửa một mô tả, hoặc đã sửa hay thêm lượt chạy vào một trang do công cụ tạo, công cụ báo `CONFLICT` và giữ nguyên chỗ đó. Hai thứ không trả lại được là giờ "Last modified" và giờ xóa mà MLflow tự ghi.

Tên trang, lời giải thích và danh sách thí nghiệm cũ nằm trong `configs/public/mlflow_pages.yaml`. Thí nghiệm không có trong danh sách thì công cụ chỉ báo, không động vào. Danh sách Experiments xếp theo lần sửa cuối; khi thứ tự 0 đến 7 bị xáo, chạy lại công cụ.
