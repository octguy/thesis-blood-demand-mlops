# Dữ liệu yếu tố bên ngoài ảnh hưởng đến cung – cầu máu ở TP.HCM

> Thu thập các yếu tố **bên ngoài bệnh viện** có thể làm nhu cầu hoặc nguồn cung máu ở TP.HCM thay đổi: sốt xuất huyết, COVID-19, tai nạn giao thông, cháy nổ, thời tiết, ngày lễ và Tết, tin về hiến máu và thiếu máu. Giai đoạn từ 01/01/2016 đến nay (khoảng 10 năm).
> Làm theo đề xuất "pipeline thu thập tin tức" của nhóm (Thịnh, 01/12/2026). Branch: `feat/external-factors-hcmc`.
> Code: [`src/bloodcast/external/`](../../src/bloodcast/external/) · Cấu hình: [`configs/external_hcmc.yaml`](../../configs/external_hcmc.yaml), [`configs/external/`](../../configs/external/) · Kết quả: [`reports/external-factors-hcmc/`](../../reports/external-factors-hcmc/)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–10 không nhắc lại.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Bulk data | | Dữ liệu được đóng gói thành file lớn để tải một lần, thay vì gọi API từng phần |
| Crawl / crawler | | Thu thập dữ liệu tự động từ website / chương trình làm việc đó |
| Data dictionary | | Bảng giải thích từng cột của một bảng dữ liệu: ý nghĩa, đơn vị, cách tính, nguồn |
| Dengue | | Tên tiếng Anh của bệnh sốt xuất huyết (do virus Dengue) |
| ERA5 | | Bộ dữ liệu thời tiết "tái phân tích" toàn cầu của châu Âu, tính lại thời tiết quá khứ cho mọi điểm trên bản đồ |
| HCDC | Trung tâm Kiểm soát Bệnh tật TP.HCM | Cơ quan công bố số ca bệnh truyền nhiễm hằng tuần của TP.HCM |
| Include / Exclude | | Từ khóa phải có / từ khóa có thì loại, dùng khi phân loại chủ đề |
| ISO week | | Cách đánh số tuần quốc tế: tuần bắt đầu thứ Hai, tuần 1 là tuần có ngày thứ Năm đầu tiên của năm |
| Missing indicator | | Cột 0/1 đi kèm một cột số, bằng 1 khi ô đó bị thiếu, để model biết "không có số" khác với "số bằng 0" |
| Observed / Interpolated | | Giá trị đo được thật / giá trị ước tính bằng cách nối hai điểm có thật |
| Regex | Regular expression | Biểu thức mẫu để tìm chuỗi ký tự theo quy tắc, ví dụ "một số đứng trước chữ ca" |
| robots.txt | | File ở gốc mỗi website ghi những đường dẫn nào chương trình tự động được / không được tải |
| Sitemap | | File XML website công bố danh sách bài viết (link, thời gian, tiêu đề) để công cụ tìm kiếm đọc |
| Ordinal | | Thang thứ bậc: số có thứ tự nhưng khoảng cách giữa các mức không nhất thiết bằng nhau, ví dụ mức giãn cách 0–4 |
| Slug | | Phần cuối của link bài viết, là tiêu đề viết không dấu nối bằng gạch ngang, ví dụ `tp-hcm-vao-mua-dich-sot-xuat-huyet` |
| Structural break | | Điểm gãy cấu trúc: từ một ngày nào đó dữ liệu đổi bản chất (ví dụ TP.HCM mở rộng địa giới), số trước và sau không so trực tiếp được |
| Trạm khí tượng | Weather station | Nơi đo thời tiết thật; trạm Tân Sơn Nhất mã WMO 48900 |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Cache | | Bản lưu tạm những gì đã tải, để lần sau dùng lại mà không tải lại |
| CC BY-NC / CC BY-SA / MIT | | Các giấy phép mở: BY-NC cấm dùng thương mại; BY-SA yêu cầu chia sẻ lại cùng giấy phép; MIT gần như tự do |
| gzip | | Định dạng nén file phổ biến |
| Host | | Tên máy chủ trong địa chỉ web, ví dụ `tuoitre.vn` |
| Live | | Chạy thật theo thời gian thực, không phải chạy lại trên dữ liệu cũ |
| LLM | Large Language Model | Mô hình ngôn ngữ lớn (như ChatGPT, Claude) |
| User-Agent | | Dòng tự giới thiệu mà chương trình gửi kèm mỗi request cho website biết ai đang truy cập |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| BeautifulSoup / lxml | Thư viện Python đọc HTML, tìm đúng phần nội dung bài báo |
| holidays | Thư viện Python có lịch ngày lễ chính thức của Việt Nam, gồm cả Tết âm lịch |
| Meteostat | Dịch vụ dữ liệu thời tiết mở, có file tải sẵn theo từng trạm |
| requests | Thư viện Python gửi request tải trang web |
| Scrapy | Thư viện Python chuyên dùng để viết crawler |

---

## 1. Vì sao cần dữ liệu này

Nhu cầu máu của bệnh viện không chỉ phụ thuộc vào lịch sử dùng máu. Các yếu tố bên ngoài làm nó thay đổi theo những cách model không tự đoán được:

| Yếu tố | Ảnh hưởng đến | Ví dụ |
|---|---|---|
| Sốt xuất huyết | Nhu cầu **tiểu cầu** tăng | Dịch lớn ở TP.HCM năm 2017, 2019, 2022 |
| COVID-19, giãn cách | Mổ theo lịch giảm (nhu cầu giảm), người hiến không ra đường được (nguồn cung giảm) | Giãn cách 07–09/2021 |
| Tai nạn giao thông, cháy nổ | Nhu cầu **hồng cầu** cấp cứu tăng đột biến | Dịp Tết, cuối tuần |
| Ngày lễ, Tết | Mổ theo lịch giảm, người hiến giảm | Tết Nguyên Đán |
| Thời tiết, mưa, ngập | Mùa mưa → sốt xuất huyết; ngập → khó đi hiến máu | Tháng 6–11 |
| Tin hiến máu, thiếu máu | Tín hiệu về **nguồn cung** | "Lễ hội Xuân Hồng", "kho máu cạn" |

Các yếu tố này sẽ được dùng làm **biến ngoại sinh** cho model (tài liệu 07, 08), khi có dữ liệu bệnh viện TP.HCM cùng giai đoạn.

## 2. Nguồn dữ liệu

| # | Nguồn | Nội dung | Phạm vi thu được | Giấy phép / điều kiện | Thu bằng |
|---|---|---|---|---|---|
| 1 | [Meteostat](https://meteostat.net/), [bulk data](https://dev.meteostat.net/bulk/) | Thời tiết theo ngày, trạm Tân Sơn Nhất (WMO 48900): nhiệt độ, mưa, gió, áp suất | 01/01/2016 → 19/03/2026, đủ mọi ngày | CC BY-NC 4.0 | File `.csv.gz` tải sẵn |
| 2 | Thư viện [`holidays`](https://pypi.org/project/holidays/) | Ngày lễ chính thức Việt Nam, gồm Tết âm lịch và ngày nghỉ bù | 2016 → nay | MIT | Tính sẵn trong thư viện |
| 3 | [WHO COVID-19 dashboard data](https://data.who.int/dashboards/covid19/data) | Số ca, số tử vong COVID-19 theo ngày, **toàn quốc** | 2020 → nay | CC BY 4.0 (WHO) | File CSV |
| 4 | [Open Development Mekong](https://data.opendevelopmentmekong.net/dataset/dataset-on-covid-19-in-vietnam-by-provinces) | COVID-19 theo tỉnh, lọc TP.HCM | **Chỉ 23 ngày** (06–29/08/2021) | CC BY-SA | File CSV |
| 5 | Nhập tay: [`configs/external/hcmc_events.yaml`](../../configs/external/hcmc_events.yaml) | 6 mốc giãn cách COVID ở TP.HCM, có mức độ 1–4 | 2020–2021 | — | Đối chiếu báo chí và văn bản (mỗi mốc có link) |
| 6 | [Tuổi Trẻ](https://tuoitre.vn/robots.txt) — sitemap | Danh mục bài: link, thời gian, tiêu đề | 613.969 bài, 2016 → 06/12/2026 | robots.txt cho phép sitemap; không lưu nội dung lên repo | Đọc 788 file sitemap |
| 7 | [Thanh Niên](https://thanhnien.vn/robots.txt) — sitemap | Danh mục bài: link, thời gian | 1.054.777 bài, 2016 → 06/12/2026 | như trên | Đọc 788 file sitemap |
| 8 | Nội dung bài Tuổi Trẻ, Thanh Niên | Văn bản các bài sốt xuất huyết và bài tổng kết tai nạn giao thông TP.HCM | 1.180 bài | Chỉ lưu trên máy, repo chỉ có link + con số | Tải từng bài, giãn cách 1 giây |

**Đã xem nhưng không dùng:**

| Nguồn | Lý do |
|---|---|
| [OpenDengue](https://opendengue.github.io/master-repo/data.html) V1.3.1 | Có số ca sốt xuất huyết TP.HCM theo tháng nhưng chỉ **1994–2010** |
| Open-Meteo archive API | robots.txt của host API cấm mọi chương trình tự động (`Disallow: /`) |
| NASA POWER API, NOAA NCEI | robots.txt cấm đường dẫn API / dữ liệu |
| VnExpress | Theo đề xuất của nhóm: chặn trình thu thập (Scrapy) |
| Viện Huyết học – Truyền máu TW (API tin tức) | Tin chủ yếu về Hà Nội, chưa dùng; có thể thêm sau nếu cần tin hiến máu toàn quốc |

## 3. Cách thu thập

```
configs/external_hcmc.yaml
        │
        ▼
 ┌──────────── src/bloodcast/external/run.py --step ... ────────────┐
 │ weather   → Meteostat                          ─┐                 │
 │ calendar  → thư viện holidays                   │                 │
 │ covid     → WHO + Open Development Mekong       │                 │
 │             + mốc giãn cách (nhập tay)          ├─► build ──► reports/external-factors-hcmc/
 │ sitemaps  → 1.578 file sitemap 2 báo            │     factors_hcmc_daily.csv (bảng chính)
 │             → phân loại chủ đề theo link+tiêu đề│     + các bảng chi tiết
 │ articles  → tải 1.180 bài → trích số liệu       ┘                 │
 └───────────────────────────────────────────────────────────────────┘
 Dữ liệu thô (cache, văn bản bài): data/raw/external/  — không commit (295 MB)
```

Chạy lại toàn bộ:
```bash
.venv/bin/python -m bloodcast.external.run --config configs/external_hcmc.yaml --step all
```
Lần đầu khoảng 50 phút (khoảng 30 phút đọc sitemap, 20 phút tải bài). Chạy lại thì dùng cache, chỉ tải phần mới.

### 3.1 Thu thập có trách nhiệm (`http.py`)
- **Tôn trọng robots.txt** của mọi website. Nguồn nào cấm thì bỏ, không tìm cách vượt qua (xem Open-Meteo ở trên).
- Mỗi website **cách nhau ít nhất 1 giây** giữa 2 request. Gặp lỗi 429 / 5xx thì chờ và thử lại, thời gian chờ tăng dần.
- **Cache** mọi thứ đã tải (nén gzip), nên chạy lại hoặc bị ngắt giữa chừng thì làm tiếp được, không tải lại.
- User-Agent ghi rõ mục đích học thuật, phi thương mại.
- **Bản quyền:** văn bản bài báo chỉ nằm trong `data/` trên máy (không commit). Repo chỉ chứa link, ngày, chủ đề và con số trích ra.

### 3.2 Phân loại chủ đề (`topics.py`, [`news_topics.yaml`](../../configs/external/news_topics.yaml))
Chưa cần tải bài: dò **từ khóa** trên link (slug) và tiêu đề sau khi bỏ dấu. Mỗi chủ đề có từ khóa **include** và **exclude** để tránh nhầm nghĩa, ví dụ "bán chạy" không phải "cháy". Bài có tên TP.HCM hoặc một quận, huyện của TP.HCM thì được đánh dấu `hcmc`.

| Chủ đề | Tuổi Trẻ | Thanh Niên |
|---|---|---|
| COVID-19 | ~17.500 | ~35.900 |
| Ngập, bão | ~3.900 | ~6.500 |
| Tai nạn giao thông | ~4.100 | ~8.800 |
| Cháy nổ | ~2.000 | ~3.600 |
| Sốt xuất huyết | ~530 | ~630 |
| Hiến máu, thiếu máu | ~420 | ~490 |
| Tay chân miệng, sởi | ~400 | ~400 |

Tổng cộng 85.173 bài khớp ít nhất một chủ đề, trong đó 10.436 bài có dấu hiệu TP.HCM trong link hoặc tiêu đề.

### 3.3 Trích số ca sốt xuất huyết (`extract.py`)
Bằng **quy tắc** (regex), không dùng LLM, đúng như đề xuất của nhóm (LLM không được sửa số hay điền chỗ thiếu):
1. Tách câu. Giữ câu có "sốt xuất huyết" và **nói về TP.HCM**: có nhắc TP.HCM, nhưng không tính tên cơ quan như "Viện Pasteur TP.HCM", và không nhắc phạm vi khác như cả nước, phía Nam, quận, huyện, phường, tỉnh khác.
2. Lấy các số đứng trước "ca / trường hợp / bệnh nhân". **Bỏ** những số là:
   - số ca tử vong, ca nặng, ca nhập viện
   - mức tăng/giảm ("tăng 329 ca so với…")
   - số của năm trước ("cùng kỳ năm 2024 (8.000 ca)")
   - trung bình 4 tuần trước
   - số của bệnh khác trong cùng câu (tay chân miệng…)
   - trường hợp vi phạm
   - ca chuyển từ tỉnh khác
3. Xếp loại số: **cộng dồn** (có "lũy kế / từ đầu năm / tính đến / N tuần đầu năm…") hoặc **số tuần** (có "tuần").
4. Gán **tuần báo cáo**: dùng số tuần trong câu (lấy số tuần gần con số nhất); nếu không có thì lấy tuần ngay trước ngày đăng bài và đánh dấu `assumed`.
5. Tổng hợp theo tuần:
   - **trung vị** của các bài cùng tuần
   - chênh lệch giữa 2 số cộng dồn liền kề
   - **nội suy** đường cộng dồn giữa 2 điểm có thật trong cùng năm (không ngoại suy)

**Đo độ chính xác.** Chấm tay mẫu 30 con số ngẫu nhiên, sửa quy tắc, rồi chấm lại trên **mẫu mới** để không "học thuộc" mẫu cũ:

| Vòng | Đúng | Lỗi chính đã sửa sau vòng này |
|---|---|---|
| 1 | 17/30 (57%) | Lấy nhầm mức tăng, số năm trước, số tử vong; số khu vực phía Nam do câu có "Viện Pasteur TP.HCM" |
| 2 | 23/30 (77%) | Số của quận/huyện; "trường hợp vi phạm"; ca chuyển viện; số trong ngoặc sau %; "tính đến tuần 27" là cộng dồn |
| 3 (mẫu mới) | **29/30 (97%)** | Số tay chân miệng trong cùng câu |

Kết quả chấm vòng 3: [`dengue_eval_sample_round3.csv`](../../reports/external-factors-hcmc/dengue_eval_sample_round3.csv). Sau vòng 3 còn sửa thêm lỗi "trong 27 tuần đầu năm" bị xếp nhầm thành số tuần (phát hiện khi xem biểu đồ). Độ chính xác 97% là trên một mẫu nhỏ (30 số), nên khoảng sai lệch còn rộng.

### 3.4 Tai nạn giao thông
Tải 79 bài tổng kết có "tai nạn giao thông" và TP.HCM trong tiêu đề, trích số vụ, số người chết, số người bị thương. Kết quả **chưa dùng được**: chỉ 27 con số, chấm tay 12 số thì khoảng một nửa sai (mức tăng/giảm, số Tết toàn quốc), đã sửa phần mức tăng/giảm. **Tín hiệu tai nạn nên dùng là số bài báo về tai nạn mỗi ngày** (cột `news_traffic_accident*`).

## 4. Kết quả

![Tổng quan dữ liệu yếu tố bên ngoài TP.HCM](../figures/external_factors_hcmc.png)

**Kiểm tra hợp lý:**
- Số bài về sốt xuất huyết đạt đỉnh đúng các năm có dịch lớn: 2017, 2019, 2022.
- Số bài COVID đạt đỉnh đúng 2 đợt dịch, trùng các mốc giãn cách nhập tay.
- Đỉnh dịch sốt xuất huyết 2022 khoảng 4.100 ca/tuần, khớp với mức báo chí mô tả.

**Độ phủ số ca sốt xuất huyết theo tuần (2016–2026, 571 tuần):**

| | Số tuần |
|---|---|
| Quan sát trực tiếp từ báo | 66 |
| Nội suy từ số cộng dồn | 169 |
| **Không có số liệu** | 336 (59%) |

Năm 2018 và 2021 gần như không có; các năm 2022, 2024, 2025 có nhiều nhất. Chưa đạt mức "≥ 70% số tuần có số ca" mà đề xuất của nhóm đặt ra để đi tiếp lên mức 2.

## 5. Các file kết quả (`reports/external-factors-hcmc/`)

| File | Nội dung | Dòng |
|---|---|---|
| `factors_hcmc_daily.csv` | **Bảng chính**: mỗi ngày 2016 → 06/12/2026 một dòng, 35 cột (xem dưới) | 3.993 |
| `weather_hcmc_daily.csv` | Thời tiết Tân Sơn Nhất | 3.731 |
| `calendar_vn_daily.csv` | Ngày lễ, Tết, cuối tuần, số ngày đến / sau Tết | 3.993 |
| `covid_vn_who_daily.csv`, `covid_hcmc_odm_daily.csv`, `covid_hcmc_restrictions_daily.csv`, `events.csv` | COVID-19 | |
| `news_topic_daily.csv` | Số bài theo chủ đề mỗi ngày (tất cả / có TP.HCM) và tổng số bài | 3.993 |
| `dengue_hcmc_extractions.csv` | Từng con số trích ra + link bài + loại + tuần | 334 |
| `dengue_hcmc_weekly.csv`, `dengue_hcmc_weekly_full.csv` | Số ca theo tuần (đủ mọi tuần, cột `source` = observed / interpolated / missing) | 571 |
| `dengue_eval_sample_round3.csv` | Mẫu chấm tay | 30 |
| `traffic_hcmc_extractions.csv` | Số liệu tai nạn (thử nghiệm) | 27 |
| `factors_hcmc_daily_numeric.csv` + `_dictionary.csv` | **Bản toàn số** của bảng chính, dùng thẳng cho model (mục 5.1) | 3.993 |
| `collection_log.json` | Thời điểm chạy và số lượng mỗi bước | |

**Các cột chính của `factors_hcmc_daily.csv`:**

| Nhóm | Cột |
|---|---|
| Thời tiết | `weather_tavg`, `weather_tmin`, `weather_tmax`, `weather_prcp` (mưa, **thiếu 64% số ngày**), `weather_wspd`, `weather_pres` |
| Lịch | `holiday_name`, `is_holiday`, `is_weekend`, `is_tet_period`, `days_to_tet`, `days_since_tet` |
| COVID | `covid_restriction_level` (0–4), `covid_restriction_event`, `covid_vn_new_cases`, `covid_vn_new_deaths` |
| Tin tức | `news_<chủ đề>`, `news_<chủ đề>_hcmc` cho 7 chủ đề, `news_total_articles` (dùng làm mẫu số) |
| Sốt xuất huyết | `dengue_cases_last_week`: số ca của tuần **đã kết thúc** gần nhất. Tuần kết thúc Chủ nhật thì từ thứ Hai tuần sau mới có số, để tránh leakage |

### 5.1 Bảng toàn số cho model: `factors_hcmc_daily_numeric.csv`

Bảng chính ở trên còn cột chữ, số bài báo chưa chuẩn hóa và chỗ thiếu không được đánh dấu. Vì vậy `build` tạo thêm một bảng **mọi cột đều là số** (code: [`numeric.py`](../../src/bloodcast/external/numeric.py)), kèm [`factors_hcmc_daily_numeric_dictionary.csv`](../../reports/external-factors-hcmc/factors_hcmc_daily_numeric_dictionary.csv) giải thích từng cột: loại, đơn vị, cách tính, nguồn, tỉ lệ thiếu, min, max.

3.993 dòng × 81 cột, chia theo loại số:

| Loại | Số cột | Ví dụ |
|---|---|---|
| 0/1 (binary) | 18 | `is_holiday`, `holiday_national_day`, `covid_restriction_high`, `dengue_missing`, `hcmc_merged_2025` |
| Thang thứ bậc (ordinal) | 3 | `covid_restriction_level` 0–4, `day_of_week`, `month` |
| Số đo thực tế | 9 | `weather_tavg` (°C), `weather_prcp` (mm), `day_of_year_sin/cos` |
| Số đếm thực tế | 23 | `news_dengue_hcmc` (bài), `covid_vn_new_cases_7d` (ca), `dengue_cases_last_week` (ca/tuần) |
| Đã chuẩn hóa | 14 | `news_<chủ đề>_per1k_7d`: số bài trên 1.000 bài của 7 ngày gần nhất |
| z-score | 14 | `news_<chủ đề>_per1k_7d_z`: tỉ lệ trên so với trung bình 365 ngày **trước đó** |

**Đã xử lý những gì so với bảng chính:**

| Vấn đề | Cách xử lý |
|---|---|
| Cột chữ `holiday_name` | Tách thành 6 cờ 0/1 theo loại lễ (Tết Dương lịch, Giỗ Tổ, 30/4, 1/5, 2/9, nghỉ bù). Tết Nguyên Đán đã có `is_tet_period` |
| Cột chữ `covid_restriction_event` | Bỏ; giữ mức 0–4 và thêm cờ `covid_restriction_any` (≥ 1), `covid_restriction_high` (≥ 3) |
| Số bài báo phụ thuộc tổng số bài trong ngày (109–1.505 bài) | Chia cho tổng số bài 7 ngày, nhân 1.000; thêm z-score để thấy lúc nào "nhiều bất thường" |
| Số ca sốt xuất huyết thiếu mà không có dấu hiệu | Thêm `dengue_missing`, `dengue_from_observed`, `dengue_from_interpolated` và `dengue_value_age_days` (số đã cũ bao nhiêu ngày, 0–21) |
| Thời tiết thiếu | Thêm `weather_missing`, `weather_prcp_missing`; bỏ `weather_wpgt`, `weather_tsun` vì trống 100% |
| COVID trước 2020 để trống | Điền 0 trước 04/01/2020 (chưa có dịch, chắc chắn bằng 0); sau 01/12/2023 WHO không còn số theo ngày nên để trống, có cờ `covid_vn_reported`. Thêm tổng 7 ngày vì WHO hay báo 0 rồi dồn số sang ngày sau |
| Gãy cấu trúc do sáp nhập | Cờ `hcmc_merged_2025` = 1 từ 01/07/2025 |

**Hai nguyên tắc:**
- **Không bịa số.** Chỗ thiếu thật vẫn để trống, kèm missing indicator; bước tạo feature của model tự chọn cách điền (ví dụ điền trung vị, hoặc để LightGBM tự xử lý ô trống).
- **Không leakage.** Giá trị ở ngày t chỉ dùng thông tin có đến hết ngày t. Các cột 7 ngày và z-score chỉ nhìn về quá khứ; test `test_numeric_table_is_all_numeric_and_leak_free` kiểm tra rằng sửa số liệu của ngày cuối không làm đổi z-score các ngày trước. Khi dự báo cho ngày mai thì dùng giá trị của hôm nay.

**Chưa làm ở bảng này** (để dành cho pipeline model, vì phải tính trên tập train): min-max scaling cho các cột số đo, và lag các cột theo đúng horizon dự báo.

## 6. Hạn chế (ghi vào báo cáo)

1. **Số ca sốt xuất huyết thiếu 59% số tuần**, vì báo không đưa tin đều mỗi tuần (chỉ đưa khi dịch tăng). Nguồn chính thức là báo cáo tuần của HCDC chưa thu được.
2. **Cách đánh số tuần của HCDC không cố định:** năm 2022 "tuần 42" là 10–16/10 (lệch 1 so với tuần ISO), năm 2026 thì khớp tuần ISO. Số tuần lấy theo câu trong bài nên có thể lệch 1 tuần.
3. **TP.HCM sáp nhập với Bình Dương và Bà Rịa – Vũng Tàu từ 01/07/2025:** số liệu từ giữa 2025 là của "TP.HCM mới", lớn hơn trước. Đây là một structural break; đã có cờ `hcmc_merged_2025` trong bảng toàn số.
4. **COVID theo TP.HCM chỉ có mốc giãn cách và 23 ngày số ca;** số ca theo ngày là của toàn quốc.
5. **Thời tiết:** lượng mưa thiếu 64% số ngày ở trạm Tân Sơn Nhất; dữ liệu trạm đến 19/03/2026.
6. **Chỉ số tin tức** đo mức độ báo chí quan tâm, không phải số sự kiện thật. Tin COVID nhiều không có nghĩa nhiều ca bệnh. Bảng toàn số đã chia cho tổng số bài (cột `_per1k_7d`).
7. **Phân loại chủ đề bằng từ khóa** chưa được đo precision (mới đo cho phần trích số ca sốt xuất huyết).

## 7. Việc tiếp theo

| Việc | Giá trị |
|---|---|
| Thu báo cáo tuần chính thức của HCDC (nếu website cho phép) | Lấp 59% số tuần còn thiếu, số liệu gốc chính xác hơn |
| Đo precision của phân loại chủ đề (chấm tay 100 bài) | Biết chỉ số tin tức đáng tin đến đâu |
| Ghép vào pipeline dự báo khi có dữ liệu bệnh viện TP.HCM | Trả lời câu hỏi của đề xuất: tin tức có giúp dự báo không |
| Chạy định kỳ mỗi tuần (phần "live" của đề xuất) | Bằng chứng thật về thu thập, giám sát, lỗi và phục hồi |

## 8. Tài liệu tham khảo

- Meteostat. *Bulk Data Interface*. https://dev.meteostat.net/bulk/ (dữ liệu CC BY-NC 4.0).
- World Health Organization. *WHO COVID-19 dashboard — data*. https://data.who.int/dashboards/covid19/data
- Open Development Mekong. *Dataset on COVID-19 in Vietnam by provinces*. https://data.opendevelopmentmekong.net/dataset/dataset-on-covid-19-in-vietnam-by-provinces
- Clarke J. et al. (2024). *A global dataset of publicly available dengue case count data*. Scientific Data 11, 296. https://doi.org/10.1038/s41597-024-03120-7 (OpenDengue, đã xem nhưng không dùng)
- Python `holidays` library. https://pypi.org/project/holidays/
- Tuổi Trẻ, Thanh Niên: sitemap và robots.txt tại https://tuoitre.vn/robots.txt, https://thanhnien.vn/robots.txt
- Nguồn các mốc giãn cách COVID-19 TP.HCM: ghi trong từng sự kiện ở [`configs/external/hcmc_events.yaml`](../../configs/external/hcmc_events.yaml) (PLO, Tuổi Trẻ, LuatVietnam, Bộ Công Thương).
- Đề xuất "Pipeline thu thập tin tức", nhóm, 01/12/2026 (file PDF của nhóm).
