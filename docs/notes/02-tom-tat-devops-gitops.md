# 02 — Tóm tắt phần DevOps: từ zalord sang GitOps với Argo CD (bản để báo cáo thầy)

> Bản ngắn của [tài liệu 01](01-thiet-ke-gitops-argocd.md), dùng để trình bày khoảng 5–10 phút.
> Chi tiết kỹ thuật, lệnh cài đặt và lý do từng quyết định nằm ở tài liệu 01.

---

## 📖 Thuật ngữ trong tài liệu này

> Mọi thuật ngữ (GitOps, Argo CD, K3s, Ansible, digest, rollback...) đã giải thích ở [tài liệu 01](01-thiet-ke-gitops-argocd.md). Tài liệu này không có từ mới.

---

## 1. Một câu tóm tắt

Lấy cách làm DevOps của dự án **zalord** (CI tự build rồi **đẩy** bản mới vào cluster), đổi sang **GitOps**: Git là nơi duy nhất ghi "hệ thống phải chạy bản nào", còn **Argo CD** nằm trong máy chủ tự **kéo** về. Đồng thời, phần Ansible được rút gọn chỉ còn việc cài **K3s trên một máy** và không mở thêm cổng mạng nào.

## 2. zalord đang làm thế nào (cách "push")

```mermaid
flowchart LR
  dev[Lập trình viên push code] --> ci[GitHub Actions<br/>test + build image]
  ci --> hub[(Docker Hub)]
  ci -- "giải mã secret (SOPS)<br/>kubectl apply" --> k8s[Cluster K3s / OKE]
  k8s -- kéo image --> hub
  sec[[GitHub Secrets:<br/>kubeconfig + khóa giải mã]] -.-> ci
```

**Điểm tốt, nên giữ:**
- Image được gắn theo mã commit và digest, không bị ghi đè.
- Mật khẩu được mã hóa trước khi đưa vào Git.
- Quyền deploy chỉ giới hạn trong một namespace.
- Có bước kiểm tra để không deploy một image chưa tồn tại.

**Điểm yếu:**

| Vấn đề | Hậu quả |
|---|---|
| GitHub giữ chìa khóa vào cluster (kubeconfig) và khóa giải mã | Lộ GitHub Secrets là lộ cả máy chủ |
| CI phải kết nối **vào** cluster | Phải mở cổng 6443 ra Internet |
| Muốn biết "đang chạy bản nào" phải đọc log CI | Không có một nơi ghi rõ trạng thái |
| Ai sửa tay trên cluster thì không ai biết | Cluster lệch khỏi code (drift) |

## 3. Thiết kế mới: GitOps với Argo CD (cách "pull")

```mermaid
flowchart LR
  dev[Merge PR vào main] --> ci[GitHub Actions<br/>test + build + quét lỗ hổng]
  ci -- "push image" --> ghcr[(GHCR)]
  ci -- "commit digest mới" --> git[(Git: deploy/)]
  subgraph server["Máy chủ: K3s single node (không mở cổng nào ngoài SSH)"]
    argo[Argo CD] -- "so sánh + sync" --> app[namespace bloodcast:<br/>API, dashboard, MLflow,<br/>Prefect, Prometheus, Grafana]
  end
  argo -- "kéo Git mỗi 3 phút" --> git
  app -- "kéo image" --> ghcr
```

Ý chính để nói với thầy:
1. **CI không còn chìa khóa vào máy chủ.** CI chỉ làm hai việc: đẩy image lên kho và ghi một dòng digest vào Git.
2. **Mọi kết nối đều đi từ máy chủ ra ngoài** (kéo Git, kéo image). Vì vậy không phải mở cổng nào, chỉ cần SSH.
3. **Git là sổ ghi chép.** Mỗi lần deploy là một commit. Muốn biết đang chạy bản nào thì xem `git log`. Muốn quay lại bản cũ thì `git revert`.
4. **Tự sửa lệch.** Ai sửa tay trên cluster, Argo CD sẽ đưa về đúng như Git (self-heal).

### Một lần deploy và một lần rollback

```mermaid
sequenceDiagram
  participant Dev as Nhóm
  participant CI as GitHub Actions
  participant Git as Git (main)
  participant Argo as Argo CD (trong máy chủ)
  participant K8s as K3s
  Dev->>Git: merge PR
  Git->>CI: kích hoạt build
  CI->>CI: test, build image, quét lỗ hổng
  CI->>Git: commit "deploy image <sha>" (ghi digest)
  Argo->>Git: kiểm tra định kỳ, thấy commit mới
  Argo->>K8s: áp manifest mới
  K8s->>K8s: thay pod lần lượt (rolling update)
  Note over Dev,K8s: Bản mới lỗi?
  Dev->>Git: git revert commit deploy
  Argo->>K8s: quay về digest cũ
```

## 4. Giữ, đổi, bỏ so với zalord

| | zalord | Thiết kế này | Vì sao |
|---|---|---|---|
| **Giữ** | Image theo commit SHA + digest | Như cũ, digest ghi trong Git | Không bị ghi đè, rollback chính xác |
| **Giữ** | Quyền tối thiểu theo namespace | AppProject chỉ cho deploy vào `bloodcast` | Cùng ý tưởng, đặt phía Argo CD |
| **Đổi** | CI chạy `kubectl apply` (push) | Argo CD kéo từ Git (pull) | CI không giữ chìa khóa, không mở cổng |
| **Đổi** | SOPS giải mã trong CI | Sealed Secrets giải mã trong cluster | Khóa giải mã không rời máy chủ |
| **Đổi** | Sửa YAML bằng `sed`/`envsubst` | Kustomize (base + overlay) | Không cần script shell dài |
| **Bỏ** | 3 môi trường dev / staging / prod | 1 môi trường `demo` | Một máy, RAM có hạn, đủ cho khóa luận |
| **Bỏ** | Kong gateway, canary, tự scale | Không dùng | Một bản mỗi service; SQLite không chạy nhiều bản cùng lúc được |

## 5. Rút gọn Ansible: chỉ còn cài K3s một máy

```mermaid
flowchart TB
  subgraph before["Trước: 3 máy, 2 nhà cloud (~1.475 dòng)"]
    direction LR
    oci[OCI] <-- WireGuard VPN --> aws[AWS]
    oci <-- WireGuard VPN --> vps[VPS Việt Nam]
  end
  subgraph after["Sau: 1 máy (~200 dòng)"]
    direction LR
    pre[1. Kiểm tra: đúng 1 máy,<br/>firewall đang tắt] --> k3s[2. Cài K3s bằng<br/>k3s-ansible chính thức] --> ready[3. Chờ node Ready]
  end
  before -- "giữ phần lõi" --> after
```

| Đã bỏ | Vì sao không cần |
|---|---|
| VPN WireGuard giữa các máy | Chỉ có một máy, không có gì để nối |
| Tự mở cổng trên firewall OCI, AWS, iptables | Một máy thì mọi lưu lượng K3s nằm trong máy. Quản trị đi qua SSH tunnel, Argo CD chỉ kết nối ra ngoài |
| Kiểm tra mạng giữa từng cặp máy | Không còn cặp máy nào |
| Tài khoản `deploy` có sudo không mật khẩu | Không cần cho việc cài K3s, bớt một rủi ro bảo mật |

Nếu máy chủ đang bật firewall, playbook **dừng lại và hướng dẫn**, chứ không tự mở cổng.

## 6. Đang ở đâu

| Việc | Trạng thái |
|---|---|
| Thiết kế (tài liệu 01) | Xong |
| Manifest Kubernetes, cấu hình Argo CD, Ansible rút gọn | Xong, đã merge (PR #4) |
| Kiểm tra tự động: cú pháp Ansible, ansible-lint, schema manifest trong CI | Đạt |
| Image build cho cả máy amd64 và arm64 | Xong |
| Tự động ghi digest khi build xong (job `promote`) | Có sẵn nhưng **đang tắt**, bật bằng biến `GITOPS_PROMOTE=true` |
| **Chạy thử trên máy chủ thật** | **Chưa làm** |
| Đo RAM thật | Chưa làm. Ước tính cần 4 GB (sát) đến 8 GB (thoải mái) |

## 7. Câu thầy có thể hỏi

| Câu hỏi | Trả lời ngắn |
|---|---|
| Sao không giữ cách push của zalord cho đơn giản? | Push bắt GitHub giữ chìa khóa vào máy chủ và phải mở cổng 6443. Pull thì không, lại có lịch sử deploy trong Git và tự sửa lệch. |
| Sao không dùng nhiều máy như bản Ansible cũ? | Khóa luận chỉ cần một môi trường demo. Một máy thì bỏ được VPN và mở cổng, ít chỗ hỏng hơn. Tài liệu 01, mục 9 ghi cách mở rộng khi cần. |
| Rollback thế nào? | `git revert` commit deploy. Argo CD tự đưa về digest cũ trong vòng khoảng 3 phút. |
| Mật khẩu để đâu? | Mã hóa bằng Sealed Secrets rồi mới đưa vào Git; chỉ cluster giải mã được. Cần có cluster thật mới tạo được bản mã hóa, nên trước mắt tạo tay hai Secret trên máy chủ (tài liệu 01, mục 5). |
| Phần MLOps liên quan gì? | Pipeline train hằng đêm (Prefect), MLflow, API dự báo, dashboard và giám sát (Prometheus, Grafana) đều chạy trong namespace `bloodcast`, được deploy theo cùng một cách. |
| Đã chạy thật chưa? | Chưa. Việc tiếp theo là thuê một VPS, chạy Ansible, cài Argo CD, rồi đo RAM và thử deploy, rollback. |
