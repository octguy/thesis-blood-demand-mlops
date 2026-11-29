---
name: glossary-sync
description: Use whenever you create or edit a Markdown doc under docs/ in this thesis repo (notes, meeting reports, summaries), before saying the doc is done. Each doc starts with its own "📖 Thuật ngữ trong tài liệu này" section that explains only the abbreviations and English terms NOT already explained in an earlier doc. There is no shared glossary file.
---

# Glossary sync

Người đọc **mới học ML/AI**. Mỗi tài liệu tự giải thích thuật ngữ ở phần đầu, nhưng **chỉ những từ mới**: từ nào đã giải thích ở tài liệu trước thì không ghi lại. **Không có file thuật ngữ dùng chung.** Người dùng không phải làm gì, Claude tự làm các bước dưới đây.

## Thứ tự đọc

`docs/notes/` theo tên file (01 → 02 → 03 → ...), rồi `docs/meetings/` theo tên file. Tài liệu mới đứng cuối thứ tự này, nên "từ đã biết" = mọi từ trong phần thuật ngữ của tất cả tài liệu đang có.

## Mẫu phần thuật ngữ

Ngay sau khối tiêu đề (tiêu đề `#` và các dòng `>` mô tả):

```markdown
---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–NN không nhắc lại, xem lại phần đầu các tài liệu đó.

### <Tên nhóm>
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| ... | ... | ... |

---
```

- Tiêu đề phần phải đúng chữ `## 📖 Thuật ngữ trong tài liệu này`, vì script dựa vào đó.
- Chia nhóm theo các tên đang dùng ở các tài liệu trước (Khái niệm chung và quy trình, Nghiệp vụ máu và y tế, Dữ liệu, Feature engineering, Bài toán và model, Đánh giá và metric — ..., Triển khai (deployment), Giám sát và train lại, Công cụ và hạ tầng — Khái niệm / Tên công cụ, Học thuật và tài liệu tham khảo). Chỉ giữ nhóm có từ.
- Không có từ mới thì thay bảng bằng một dòng: `> 📖 Không có thuật ngữ mới. Các từ đã giải thích ở tài liệu 01–NN.`

## Các bước

1. Viết xong nội dung tài liệu.
2. Tìm từ chưa được giải thích:
   ```bash
   python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py docs/path/to/file.md
   ```
   Script báo **"Còn thiếu"** (từ dùng trong tài liệu chưa giải thích ở tài liệu này lẫn các tài liệu trước) và **"Lặp lại"** (từ trong phần thuật ngữ đã có ở tài liệu trước → xóa đi). Script chỉ gợi ý theo heuristic: tự đọc lướt thêm để bắt cụm từ nhiều chữ và thuật ngữ tiếng Việt chuyên ngành; tên riêng / từ thông dụng / tiếng Việt không dấu thì thêm vào `IGNORE` trong script.
3. Thêm các từ còn thiếu vào phần thuật ngữ của tài liệu:
   - tiếng Việt đơn giản, một câu; thêm ví dụ về bài toán máu nếu giúp dễ hiểu
   - không dùng từ chuyên môn chưa được giải thích để giải thích
   - gộp từ cùng họ vào một dòng: `Naive / Seasonal naive`
4. Sắp xếp và kiểm tra lại:
   ```bash
   python3 -I .claude/skills/glossary-sync/scripts/sort_glossary.py docs/path/to/file.md
   python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py docs/path/to/file.md
   ```
   Mong muốn: `Không có vấn đề nào.`

## Khi sửa tài liệu cũ
Phần mới thêm có từ chưa giải thích ở tài liệu đó hay các tài liệu trước nó thì thêm vào phần thuật ngữ của chính tài liệu đó. Không chuyển hay xóa từ ở tài liệu khác. Chạy `check_glossary.py` không tham số để chắc các tài liệu sau không bị lặp.

## Quy ước khác
- Trong nội dung, **giữ nguyên thuật ngữ tiếng Anh** (drift, rollback, pipeline...), không dịch từng chữ.
- Khi báo cáo xong việc, nói ngắn gọn đã giải thích những từ mới nào.
