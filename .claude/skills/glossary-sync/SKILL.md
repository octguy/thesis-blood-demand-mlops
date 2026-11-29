---
name: glossary-sync
description: Use whenever you create a new Markdown doc under docs/ in this thesis repo (notes, meeting reports, summaries), before saying the doc is done. The doc must start with a short section explaining only the abbreviations and English terms that have NOT been explained in any earlier doc; docs/notes/00-thuat-ngu.md is the running record of terms already explained.
---

# Glossary sync

Người đọc **mới học ML/AI**, nhưng không muốn đọc lại những từ đã được giải thích. Vì vậy mỗi tài liệu mới tự có phần thuật ngữ ở đầu, **chỉ gồm từ mới**. Người dùng không phải làm gì thêm, mọi bước dưới đây Claude tự làm.

## Quy ước

- `docs/notes/00-thuat-ngu.md` là **sổ ghi những từ người dùng đã được giải thích**. Từ nào đã có trong đó thì coi như người dùng đã biết.
- Mỗi tài liệu **mới** có một phần ở đầu, ngay sau khối tiêu đề:

  ```markdown
  ---

  ## 📖 Thuật ngữ mới trong tài liệu này

  > Chỉ liệt kê từ chưa giải thích ở các tài liệu trước. Từ cũ tra trong [Bảng thuật ngữ](00-thuat-ngu.md).

  | Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
  |---|---|---|
  | ... | ... | ... |

  ---
  ```

  File trong `docs/meetings/` thì link là `../notes/00-thuat-ngu.md`.
- Không có từ mới nào thì chỉ để một dòng: `> 📖 Không có thuật ngữ mới. Từ cũ tra trong [Bảng thuật ngữ](00-thuat-ngu.md).`
- Các tài liệu cũ (01–04, báo cáo 02/12) giữ nguyên như hiện tại, không cần sửa lại.

## Các bước (khi viết xong một tài liệu mới)

1. Tìm ứng viên chưa có trong sổ:
   ```bash
   python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py docs/path/to/file.md
   ```
   Script chỉ gợi ý theo heuristic. Tự đọc lướt thêm để bắt cụm từ nhiều chữ và thuật ngữ tiếng Việt chuyên ngành.
2. Loại bỏ tên riêng, từ thông dụng, từ tiếng Việt không dấu (có thể thêm vào `IGNORE` trong script).
3. Viết phần **"Thuật ngữ mới trong tài liệu này"** ở đầu tài liệu với các từ còn lại:
   - tiếng Việt đơn giản, một câu; thêm ví dụ về bài toán máu nếu giúp dễ hiểu
   - không dùng từ chuyên môn chưa được giải thích để giải thích
   - xếp A–Z
4. Chép đúng các dòng đó vào nhóm phù hợp trong `00-thuat-ngu.md` để lần sau coi là "đã biết", rồi chạy:
   ```bash
   python3 -I .claude/skills/glossary-sync/scripts/sort_glossary.py
   ```
5. Chạy lại bước 1 để chắc không còn sót.

## Khi sửa một tài liệu đã có
Nếu phần thêm vào có từ mới, thêm từ đó vào phần thuật ngữ ở đầu chính tài liệu đó (hoặc tạo phần này nếu tài liệu chưa có) và vào `00-thuat-ngu.md`.

## Quy ước viết khác
- Trong nội dung, **giữ nguyên thuật ngữ tiếng Anh** (drift, rollback, pipeline...), không dịch từng chữ.
- Khi báo cáo xong việc, nói ngắn gọn đã giải thích những từ mới nào.
