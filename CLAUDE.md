# CLAUDE.md

Khóa luận: hệ thống MLOps dự báo nhu cầu máu cho bệnh viện. Tài liệu viết bằng tiếng Việt, nhưng **mọi commit message viết bằng tiếng Anh**.

## Git workflow

- Làm xong một thay đổi thì commit ở máy. **Trước MỖI lần push phải hỏi người dùng và chờ đồng ý**; đồng ý lần trước không tính cho lần sau.
- Mỗi commit là một thay đổi có ý nghĩa riêng. Nhiều việc không liên quan thì tách thành nhiều commit.
- **Không** force push, rewrite history, xóa branch hay đổi visibility của repo khi chưa hỏi người dùng.
- **Không bao giờ** commit bất cứ thứ gì sinh ra từ dữ liệu bệnh viện: báo cáo, dự báo, số liệu giám sát, biểu đồ, cấu hình, con số chép vào tài liệu. Kết quả chỉ ghi vào `data/private_reports/`, cấu hình đặt tên `configs/hospital*.yaml` (git bỏ qua cả hai; code từ chối ghi kết quả ra chỗ khác).
- **Không bao giờ** commit dữ liệu bệnh viện (`data/`), model (`models/`), file `.env` hay secret. `.gitignore` đã chặn (chỉ cho phép con trỏ `data/*.dvc`), nhưng vẫn kiểm tra `git status` trước khi commit.

## Commit convention

Theo [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<body>
```

**Subject**
- Tiếng Anh, thể mệnh lệnh (`add`, `fix`, `update`; không dùng `added`, `adds`)
- Viết thường chữ đầu, không có dấu chấm cuối, tối đa 72 ký tự

**Type**

| Type | Dùng khi |
|---|---|
| `feat` | Thêm chức năng mới cho hệ thống (pipeline, API, dashboard, model mới) |
| `fix` | Sửa lỗi trong code hoặc sửa nội dung sai trong tài liệu |
| `docs` | Thêm / sửa tài liệu, báo cáo, README |
| `refactor` | Sửa code nhưng không đổi hành vi |
| `test` | Thêm / sửa test |
| `exp` | Thí nghiệm model (cấu hình thử nghiệm, benchmark) |
| `build` | Docker, dependency (`requirements.txt`, `requirements.lock.txt`) |
| `ci` | GitHub Actions, CI/CD |
| `chore` | Việc lặt vặt: cấu trúc thư mục, `.gitignore`, công cụ hỗ trợ |

**Scope** (không bắt buộc, chọn một)
`report`, `data`, `features`, `models`, `pipeline`, `serving`, `monitoring`, `infra`, `repo`

**Body** (không bắt buộc với thay đổi nhỏ)
- Gạch đầu dòng, nói **cái gì đổi và tại sao**, không kể lại diff
- Ngắt dòng khoảng 72 ký tự

**Ví dụ**
```
feat(pipeline): add daily ingest and validation flow
exp(models): benchmark LightGBM against seasonal naive baseline
chore(data): configure DVC remote for anonymized hospital demand
```
