# CLAUDE.md

Khóa luận: hệ thống MLOps dự báo nhu cầu máu cho bệnh viện. Tài liệu viết bằng tiếng Việt, nhưng **mọi commit message viết bằng tiếng Anh**.

## Git workflow

- Làm xong một thay đổi thì commit ở máy. **Trước MỖI lần push phải hỏi người dùng và chờ đồng ý**; đồng ý lần trước không tính cho lần sau.
- Mỗi commit là một thay đổi có ý nghĩa riêng. Nhiều việc không liên quan thì tách thành nhiều commit.
- **Không** force push, rewrite history, xóa branch hay đổi visibility của repo khi chưa hỏi người dùng.
- **Không bao giờ** commit bất cứ thứ gì sinh ra từ dữ liệu bệnh viện: báo cáo, dự báo, số liệu giám sát, biểu đồ, cấu hình, con số chép vào tài liệu. Kết quả chỉ ghi vào `data/private_reports/`, cấu hình đặt tên `configs/hospital*.yaml` (git bỏ qua cả hai; code từ chối ghi kết quả ra chỗ khác).
- **Không bao giờ** commit dữ liệu bệnh viện (`data/`), model (`models/`), file `.env` hay secret. `.gitignore` đã chặn, nhưng vẫn kiểm tra `git status` trước khi commit.

## Commit convention

Theo [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<body>

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```

**Subject**
- Tiếng Anh, thể mệnh lệnh (`add`, `fix`, `update`; không dùng `added`, `adds`)
- Viết thường chữ đầu, không có dấu chấm cuối, tối đa 72 ký tự

**Type**

| Type | Dùng khi |
|---|---|
| `feat` | Thêm chức năng mới cho hệ thống (pipeline, API, dashboard, model mới) |
| `fix` | Sửa lỗi trong code hoặc sửa nội dung sai trong tài liệu |
| `docs` | Thêm / sửa tài liệu, ghi chú, biên bản họp, README |
| `refactor` | Sửa code nhưng không đổi hành vi |
| `test` | Thêm / sửa test |
| `exp` | Thí nghiệm model (notebook, cấu hình thử nghiệm, kết quả benchmark) |
| `build` | Docker, dependency (`requirements.txt`, `uv.lock`) |
| `ci` | GitHub Actions, CI/CD |
| `chore` | Việc lặt vặt: cấu trúc thư mục, `.gitignore`, công cụ hỗ trợ, skill của Claude |

**Scope** (không bắt buộc, chọn một)
`notes`, `meetings`, `report`, `slides`, `data`, `features`, `models`, `pipeline`, `serving`, `monitoring`, `infra`, `skill`, `repo`

**Body** (không bắt buộc với thay đổi nhỏ)
- Gạch đầu dòng, nói **cái gì đổi và tại sao**, không kể lại diff
- Ngắt dòng khoảng 72 ký tự

**Ví dụ**
```
docs(meetings): add notes for 2026-12-05 advisor meeting
feat(pipeline): add daily ingest and validation flow
exp(models): benchmark LightGBM against seasonal naive baseline
chore(skill): track glossary per doc instead of a shared file
```

## Nhật ký làm việc

- Sau mỗi lần làm việc có thay đổi đáng kể, cập nhật [docs/nhat-ky-lam-viec.md](docs/nhat-ky-lam-viec.md): mục mới nhất ở trên cùng, theo ngày.
- Mỗi mục ghi: **đã làm gì**, **phát hiện gì**, **sửa gì và vì sao**, điều gì **chưa chắc chắn**, kèm mã commit liên quan. Viết cho người mới học ML đọc hiểu.
- Cập nhật bảng **"Việc đang chờ"** ở cuối file.
- Commit nhật ký cùng với thay đổi mà nó mô tả (hoặc ngay sau đó).

## Tài liệu

- Mỗi tài liệu trong `docs/` bắt đầu bằng mục `## 📖 Thuật ngữ trong tài liệu này`, chỉ giải thích từ **mới** (chưa có ở tài liệu trước). Làm theo skill `glossary-sync`.
- Trong nội dung giữ nguyên thuật ngữ tiếng Anh (drift, rollback, pipeline...), không dịch từng chữ.
