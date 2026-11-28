---
name: glossary-sync
description: Keep the shared glossary docs/notes/00-thuat-ngu.md in sync whenever a Markdown doc under docs/ is created or edited (notes, meeting reports, summaries). Use it every time you write or update a doc in this thesis repo, before saying the doc is done — new abbreviations and English terms (MAE, drift, rollback, pipeline...) must be explained in the glossary for a reader who is new to ML.
---

# Glossary sync

Người đọc tài liệu của dự án này **mới học ML/AI**. Mọi từ viết tắt và thuật ngữ tiếng Anh đều phải được giải thích trong **một file dùng chung**: `docs/notes/00-thuat-ngu.md`. Các tài liệu khác không có bảng thuật ngữ riêng, chỉ có một dòng link tới file này.

## Khi nào dùng

Mỗi lần **tạo mới hoặc sửa** một file `.md` trong `docs/` (trừ chính `00-thuat-ngu.md`). Làm các bước dưới đây **sau khi viết xong nội dung**, trước khi báo là đã xong.

## Các bước

### 1. Tài liệu mới phải có dòng link ở đầu
Ngay sau khối tiêu đề (tiêu đề `#` và các dòng `>` mô tả), thêm:

```markdown
---

> 📖 **Gặp từ viết tắt / thuật ngữ tiếng Anh chưa hiểu?** Tra trong [Bảng thuật ngữ](00-thuat-ngu.md).

---
```

Đường dẫn là tương đối: file trong `docs/notes/` dùng `00-thuat-ngu.md`; file trong `docs/meetings/` dùng `../notes/00-thuat-ngu.md`. **Không** tạo bảng thuật ngữ riêng trong tài liệu.

### 2. Chạy script tìm thuật ngữ còn thiếu
Từ thư mục gốc repo:

```bash
python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py docs/path/to/file.md
```

Bỏ tham số để quét toàn bộ `docs/`. Script in ra các **ứng viên**: từ viết tắt và từ tiếng Anh xuất hiện trong tài liệu nhưng chưa có trong bảng. Đây chỉ là gợi ý theo heuristic, phải đọc lại để quyết định.

Script **không bắt được**: cụm từ nhiều chữ mà từng chữ đã có trong bảng (ví dụ "feature store" khi bảng đã có "feature" và "store"), và thuật ngữ tiếng Việt chuyên ngành (chế phẩm, tồn kho). Vì vậy **luôn tự đọc lướt tài liệu** để tìm thêm.

### 3. Phân loại từng ứng viên
| Trường hợp | Xử lý |
|---|---|
| Thuật ngữ / viết tắt người mới có thể không hiểu | Thêm vào bảng (bước 4) |
| Từ đã có trong bảng dưới dạng khác (số nhiều, gộp chung dòng `A / B`) | Sửa dòng có sẵn để chứa dạng mới, không tạo dòng trùng |
| Tên riêng, từ tiếng Anh thông dụng, từ tiếng Việt không dấu | Thêm vào `IGNORE` trong `scripts/check_glossary.py` |

### 4. Thêm vào `docs/notes/00-thuat-ngu.md`
- Chọn **đúng nhóm** trong 10 nhóm (xem mục lục ở đầu file). Không chắc thì chọn nhóm gần nhất; chỉ tạo nhóm mới khi thật sự cần, và nhớ thêm vào mục lục.
- Chèn đúng **thứ tự A–Z** trong bảng của nhóm đó.
- Định dạng dòng: `| Thuật ngữ | Viết đầy đủ (nếu là viết tắt) | Giải thích dễ hiểu |`. Các bảng 2 cột (mục 6.2, 9.2) thì giữ 2 cột.
- Viết giải thích:
  - bằng tiếng Việt đơn giản, như giải thích cho sinh viên chưa học ML
  - một câu là đủ; thêm ví dụ về bài toán máu nếu giúp dễ hiểu ("Lag 7 = số đơn vị máu dùng 7 ngày trước")
  - không dùng thuật ngữ khác chưa có trong bảng để giải thích
- Gộp các từ cùng họ vào một dòng: `Naive / Seasonal naive`, `Merge / Push / Pull`.
- **Không xóa** thuật ngữ cũ dù tài liệu vừa sửa không còn dùng tới — tài liệu khác có thể vẫn dùng.

### 5. Sắp xếp và kiểm tra lại
```bash
python3 -I .claude/skills/glossary-sync/scripts/sort_glossary.py
python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py docs/path/to/file.md
```
`sort_glossary.py` xếp lại mọi bảng theo A–Z (bỏ dấu tiếng Việt khi so sánh) và cảnh báo thuật ngữ trùng; thêm `--check` để chỉ báo mà không sửa. Kết quả mong muốn của `check_glossary.py`: `Không có ứng viên nào bị thiếu`, hoặc chỉ còn những từ đã quyết định bỏ qua.

## Khi được gọi trên chính `00-thuat-ngu.md`
Đây là yêu cầu **rà soát bảng thuật ngữ**:
1. `sort_glossary.py --check` → nếu sai thứ tự thì chạy không có `--check` để sửa; gộp tay các dòng trùng.
2. Đọc từng giải thích: nếu dùng từ chuyên môn chưa có trong bảng (ví dụ "server", "attention") thì viết lại cho dễ hiểu hoặc thêm từ đó vào bảng.
3. Kiểm tra mục lục khớp với các tiêu đề nhóm.
4. Chạy `check_glossary.py` không tham số để chắc mọi tài liệu trong `docs/` vẫn được phủ đủ.

## Quy ước viết tài liệu liên quan
- Trong nội dung tài liệu, **giữ nguyên thuật ngữ tiếng Anh** (drift, rollback, pipeline...), không dịch từng chữ. Bảng thuật ngữ là nơi giải thích.
- Khi báo cáo xong việc cho người dùng, nói ngắn gọn đã thêm những thuật ngữ nào vào bảng.
