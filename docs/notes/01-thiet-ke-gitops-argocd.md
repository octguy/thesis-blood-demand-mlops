# 01 — Thiết kế GitOps với Argo CD trên K3s single node

> Lấy thiết kế DevOps của repo [`thinh0704hcm/zalord`](https://github.com/thinh0704hcm/zalord) (ứng dụng nhắn tin, cùng tác giả phần Ansible), giữ ý tưởng tốt, đổi cách deploy từ **push** (CI chạy `kubectl apply`) sang **GitOps pull** (Argo CD trong cluster tự kéo Git), áp dụng cho hệ thống dự báo nhu cầu máu (bloodcast).
> Đi kèm: Ansible rút gọn còn cài K3s một node (`devops/ansible/`), manifest Kubernetes (`deploy/k8s/`), định nghĩa Argo CD (`deploy/argocd/`).

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Đây là tài liệu đầu tiên trong `docs/`, nên mọi từ chuyên môn đều được giải thích ở đây.

### Khái niệm chung và quy trình
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Artifact | — | File mà một lần chạy CI để lại (báo cáo, danh sách image) cho bước sau tải về |
| Branch / Merge / PR / Branch protection | Pull Request | Branch: nhánh code riêng. PR: đề nghị gộp nhánh vào `main` để người khác xem trước. Merge: gộp. Branch protection: luật GitHub cấm đẩy thẳng vào `main` |
| CI / CD | Continuous Integration / Continuous Delivery | CI: mỗi lần đẩy code thì máy tự chạy test, build. CD: tự đưa bản đã build lên máy chạy thật |
| Codebase | — | Toàn bộ mã nguồn của một dự án |
| DevOps | Development + Operations | Cách làm để code viết xong được build, kiểm tra, deploy và vận hành một cách tự động, lặp lại được |
| Drift (cấu hình) | — | Cluster bị lệch khỏi Git, ví dụ ai đó sửa tay bằng `kubectl edit` |
| GitOps | — | Git là nơi duy nhất ghi "hệ thống phải trông như thế nào"; một chương trình trong cluster liên tục so cluster với Git và sửa cho khớp |
| MLOps | Machine Learning Operations | DevOps áp dụng cho hệ thống ML: thêm train lại model, theo dõi model, lưu lịch sử thí nghiệm |
| Plugin | — | Phần cắm thêm để một công cụ làm được việc nó không có sẵn |
| Polling / Webhook | — | Polling: cứ vài phút tự hỏi "có gì mới không". Webhook: bên kia chủ động gọi báo khi có thay đổi (cần mở cổng để nhận) |
| Privacy guard | — | Các kiểm tra của repo đảm bảo dữ liệu bệnh viện không bao giờ vào Git hay image |
| Promote / Promotion | — | Đưa một bản build đã qua kiểm tra lên môi trường tiếp theo (ví dụ từ staging lên production) |
| Pull / Push (deploy) | — | Push: CI từ bên ngoài đẩy thay đổi vào máy chủ (cần chìa khóa vào cluster). Pull: chương trình trong cluster tự kéo thay đổi từ Git về |
| Render | — | Biến khai báo gọn (base + overlay) thành file YAML đầy đủ cuối cùng |
| Rollback | — | Quay về phiên bản chạy tốt trước đó khi bản mới lỗi |
| Script / Shell | — | Script: tệp lệnh chạy tự động. Shell: chương trình chạy lệnh dòng lệnh (bash) |
| SHA (commit) | Secure Hash Algorithm | Mã định danh duy nhất của một commit Git, ví dụ `a66fad3`; dùng làm tag image để biết image build từ commit nào |
| Single source of truth | — | Chỉ một nơi giữ thông tin gốc, mọi nơi khác đọc từ đó; ở đây là Git |
| Staging / Production (prod) / Demo | — | Các môi trường chạy: staging để thử trước, production cho người dùng thật, demo là môi trường trình diễn của khóa luận |
| Terminal | — | Cửa sổ gõ lệnh |
| Token / PAT / Credential | Personal Access Token | Credential: thông tin đăng nhập. Token: chuỗi bí mật thay mật khẩu; PAT là token GitHub của một người, loại fine-grained giới hạn được từng quyền và từng repo |
| Traffic | — | Lưu lượng: các request/gói tin đi qua mạng |

### Triển khai (deployment)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| App of Apps | — | Một Application gốc trỏ vào thư mục chứa các Application khác, để chỉ cần cài tay một thứ duy nhất |
| Application (Argo CD) | — | Một khai báo: "lấy thư mục X trong repo Git Y, deploy vào namespace Z" |
| AppProject | — | "Hàng rào" của Argo CD: giới hạn một nhóm Application được lấy code từ đâu và deploy vào đâu |
| Bootstrap | — | Bước khởi tạo chạy lần đầu; ở đây là Job đo mức tham chiếu và train model đầu tiên |
| Canary | — | Cho một phần nhỏ lưu lượng chạy bản mới trước, ổn mới chuyển hết |
| Container / Image / Registry | — | Image: gói chứa code + thư viện để chạy ở đâu cũng giống nhau. Container: image đang chạy. Registry: kho chứa image (Docker Hub, GHCR) |
| Digest | — | Mã băm `sha256:...` định danh duy nhất một image; khác tag, digest không bao giờ bị ghi đè |
| HA | High Availability | Thiết kế để một máy hỏng hệ thống vẫn chạy, cần nhiều node |
| Hook / Sync wave (sync-wave) | — | Hook: tài nguyên Argo CD chạy ở một thời điểm của lần sync (ví dụ Job chạy một lần). Sync wave: số thứ tự, wave nhỏ được tạo và Healthy trước wave lớn |
| Init container | — | Container chạy xong trước container chính của pod, thường để chuẩn bị dữ liệu |
| Manifest | — | File YAML mô tả một tài nguyên Kubernetes cần có |
| Multi-arch | Multi-architecture | Một tên image chứa bản cho nhiều loại CPU (amd64, arm64) |
| Overlay / Base | — | Kustomize: base là phần chung, overlay là phần chỉnh riêng cho một môi trường |
| Prune / Self-heal (selfHeal) | — | Prune: thứ bị xóa khỏi Git thì Argo CD xóa khỏi cluster. Self-heal: ai sửa tay thì Argo CD đưa về đúng Git |
| Reconcile / Sync | — | Reconcile: vòng lặp so sánh trạng thái thật với trạng thái mong muốn. Sync: hành động áp Git vào cluster |
| Replica / Scale / HPA | Horizontal Pod Autoscaler | Replica: một bản sao pod. Scale: tăng giảm số bản sao. HPA: tự scale theo tải |
| Rolling update / Recreate | — | Hai cách thay pod khi deploy: rolling update bật pod mới trước rồi tắt pod cũ; Recreate tắt hết pod cũ rồi mới bật pod mới |
| Spec | Specification | Phần mô tả "muốn gì" trong manifest; spec của pod đổi (ví dụ digest mới) thì Kubernetes thay pod |
| Tag (image) | — | Nhãn dễ đọc của image như `main`, `v1.2`; có thể bị gắn lại sang image khác |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| API server | — | Thành phần trung tâm của Kubernetes, mọi lệnh `kubectl` và mọi chương trình đều nói chuyện qua nó (cổng 6443) |
| Base64 | — | Cách viết dữ liệu nhị phân thành chữ thường; không phải mã hóa, ai cũng giải được |
| Bind | — | Cho một chương trình nghe trên một địa chỉ + cổng, ví dụ `127.0.0.1:8000` chỉ nghe trong máy |
| Cluster | — | Một nhóm máy (ở đây chỉ một máy) chạy Kubernetes chung |
| ClusterIP | — | Loại Service chỉ gọi được từ bên trong cluster |
| ClusterRole / ServiceAccount | — | ServiceAccount: tài khoản cho chương trình (không phải người). ClusterRole: bộ quyền áp dụng cho cả cluster |
| CNI / Flannel / VXLAN | Container Network Interface | Lớp mạng nối các pod; flannel là CNI mặc định của K3s, VXLAN là cách nó gói gói tin giữa các node |
| Config | Configuration | Cấu hình |
| ConfigMap / Secret | — | Tài nguyên Kubernetes chứa cấu hình (ConfigMap) hoặc thông tin nhạy cảm như mật khẩu (Secret) để gắn vào pod |
| Control plane / Node / Agent | — | Node là một máy trong cluster. Control plane là phần điều khiển (API server, scheduler). Agent (worker) là node chỉ chạy workload |
| CRD | Custom Resource Definition | Cách thêm loại tài nguyên mới vào Kubernetes, ví dụ `Application` của Argo CD |
| Deployment / Job / Service / Pod | — | Pod: một hoặc vài container chạy cùng nhau. Deployment: giữ một số pod luôn chạy. Job: chạy tới khi xong rồi dừng. Service: tên + địa chỉ cố định để gọi tới pod |
| DNS / CoreDNS | Domain Name System | DNS đổi tên (như `api`) thành địa chỉ IP; CoreDNS là DNS bên trong cluster |
| docker-registry (Secret) | — | Loại Secret chứa thông tin đăng nhập registry để kéo image riêng tư |
| Domain / URL / TLS | Transport Layer Security | Domain: tên miền. URL: địa chỉ đầy đủ. TLS: mã hóa kết nối, cái làm nên `https` |
| Firewall / Security group / Port | — | Port: "cửa" mạng đánh số của máy. Firewall: luật chặn/mở cửa trên máy (ufw, firewalld, iptables). Security group: firewall do nhà cung cấp cloud quản lý bên ngoài máy |
| hostPath | — | Gắn một thư mục có sẵn trên node vào pod |
| Idempotent | — | Chạy lại nhiều lần vẫn cho cùng kết quả, không làm hỏng gì |
| Ingress | — | Cửa vào HTTP/HTTPS từ Internet tới các Service trong cluster |
| Join | — | Một node mới đăng ký vào cluster đã có |
| Kubeconfig | — | File chứa địa chỉ API server và chứng chỉ để `kubectl` đăng nhập cluster |
| Kubelet | — | Chương trình trên mỗi node, nhận lệnh từ API server để chạy pod và kéo image |
| Kubernetes / K8s / K3s | — | Kubernetes: hệ thống chạy và quản lý container trên nhiều máy. K3s: bản Kubernetes gọn nhẹ, cài bằng một file, hợp với một máy chủ nhỏ |
| Namespace | — | "Thư mục" trong cluster để tách nhóm tài nguyên, ví dụ `bloodcast`, `argocd` |
| Package (GHCR) | — | Mỗi image trên GHCR là một package, có quyền xem riêng |
| PVC / StorageClass / local-path | PersistentVolumeClaim | PVC: yêu cầu một ổ đĩa lưu dữ liệu không mất khi pod khởi động lại. StorageClass: loại ổ. local-path: loại mặc định của K3s, dùng thư mục trên đĩa node |
| RAM / GB / GiB | — | RAM: bộ nhớ đang chạy của máy. GiB = 1024³ byte, gần bằng GB (10⁹ byte) |
| RBAC | Role-Based Access Control | Phân quyền theo vai trò: tài khoản nào được làm gì trên tài nguyên nào |
| ReadWriteOnce | — | Chế độ PVC: gắn được (đọc + ghi) trên **một node**; nhiều pod trên cùng node vẫn dùng chung được |
| Repository / repoURL | — | Repository: kho Git. `repoURL`: địa chỉ kho Git trong Application của Argo CD |
| Server-side / Client-side apply | — | Để API server tự gộp thay đổi thay vì `kubectl`; cần cho manifest rất lớn như CRD của Argo CD |
| Single node | — | Cluster chỉ có một máy, máy đó vừa là control plane vừa chạy workload |
| SSH tunnel / Port-forward | — | Đi nhờ kết nối SSH (hoặc `kubectl port-forward`) để mở cổng trên máy chủ thành cổng trên laptop, không phải mở cổng ra Internet |
| sudo / Admin | — | Admin: tài khoản quản trị. sudo: chạy một lệnh với quyền root |
| TCP / UDP | — | Hai kiểu gửi dữ liệu qua mạng: TCP chắc chắn tới và đúng thứ tự, UDP nhanh nhưng không đảm bảo |
| Volume | — | Ổ đĩa / thư mục gắn vào container để đọc ghi dữ liệu |
| VPN / WireGuard | Virtual Private Network | Mạng riêng ảo nối các máy ở nhiều nơi như cùng một mạng LAN; WireGuard là một phần mềm VPN |
| VPS | Virtual Private Server | Máy chủ ảo thuê theo tháng |
| Workload | — | Các chương trình chạy trên cluster (API, scheduler, dashboard...) |

### Công cụ và hạ tầng — Tên công cụ
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| age / SOPS | Secrets OPerationS | SOPS mã hóa giá trị trong file YAML bằng khóa age, để file mật khẩu nằm được trong Git |
| Ansible / Playbook / Play / Role / Inventory / Collection | — | Ansible: công cụ SSH vào máy chủ và cài đặt theo kịch bản. Playbook: kịch bản, gồm nhiều play (mỗi play chạy một nhóm việc trên một nhóm máy). Role: kịch bản đóng gói dùng lại được. Inventory: danh sách máy. Collection: gói chứa nhiều role/module tải từ Galaxy hoặc Git |
| ansible-lint / Profile | — | Công cụ kiểm tra lỗi và cách viết của playbook Ansible; profile là mức độ khắt khe, `production` là mức cao nhất |
| Argo CD | — | Chương trình GitOps chạy trong cluster: đọc Git, so với cluster, tự sync |
| Argo CD Image Updater | — | Thành phần phụ của Argo CD tự theo dõi registry và cập nhật image; ở đây không dùng |
| Docker / Docker Compose | — | Docker build và chạy container. Compose chạy cả nhóm container bằng một file `docker-compose.yml` (cách repo chạy hiện nay) |
| Dockerfile | — | File công thức build image |
| GHCR | GitHub Container Registry | Registry image của GitHub, repo này đẩy image lên `ghcr.io/octguy/thesis-blood-demand-mlops` |
| GitHub Actions / Workflow / Runner | — | Dịch vụ CI của GitHub. Workflow: file `.github/workflows/*.yml`. Runner: máy chạy workflow (của GitHub hoặc tự host) |
| Grafana / Prometheus | — | Prometheus thu thập số đo (metric) theo thời gian; Grafana vẽ dashboard từ đó |
| Helm / Chart | — | Trình quản lý gói cho Kubernetes; chart là một gói manifest có tham số |
| Java | — | Ngôn ngữ lập trình một số service của zalord dùng |
| k3s-ansible | — | Bộ Ansible chính thức của dự án K3s để cài cluster |
| Kong / HTTPRoute | — | Kong: API gateway zalord dùng để định tuyến HTTP. HTTPRoute: tài nguyên Gateway API khai báo đường đi |
| KSOPS | — | Plugin Kustomize để giải mã file SOPS lúc render |
| kubeconform | — | Công cụ kiểm tra manifest đúng schema Kubernetes mà không cần cluster |
| kubectl | — | Dòng lệnh để điều khiển Kubernetes |
| Kustomize | — | Công cụ (có sẵn trong `kubectl`) ghép base + overlay thành manifest hoàn chỉnh, không dùng template |
| MLflow / Prefect | — | MLflow lưu lịch sử train và model. Prefect lên lịch và chạy các flow (pipeline) hằng đêm |
| OCI / AWS / OKE | Oracle Cloud Infrastructure / Amazon Web Services / Oracle Kubernetes Engine | Các nhà cung cấp cloud; OKE là Kubernetes có sẵn của Oracle mà zalord dùng cho production |
| repo-server | — | Thành phần của Argo CD tải Git và render manifest |
| Sealed Secrets (sealed-secrets) / kubeseal | — | Controller trong cluster giữ khóa riêng; `kubeseal` mã hóa Secret bằng khóa công khai thành SealedSecret, commit được vào Git |
| SQLite | — | Cơ sở dữ liệu nằm gọn trong một file, MLflow, Prefect và kho vận hành dùng |
| Streamlit / FastAPI / Uvicorn | — | Streamlit: thư viện làm dashboard web bằng Python. FastAPI: thư viện làm API. Uvicorn: chương trình chạy app FastAPI |
| Traefik | — | Ingress controller có sẵn trong K3s |
| ufw / firewalld / iptables | — | Các công cụ firewall trên Linux (ufw thường có trên Ubuntu, firewalld trên RHEL; cả hai đứng trên iptables/nftables) |
| Zenodo | — | Kho dữ liệu khoa học mở; repo dùng bộ dữ liệu tiểu cầu công khai ở đây |

---

## 1. Mục tiêu và phạm vi

Hiện tại hệ thống chạy bằng `docker compose up` trên một máy, CI build image lên GHCR,
còn việc cập nhật máy chủ là làm tay (`docker compose pull`). Tài liệu này thiết kế bước
tiếp theo:

1. Một máy chủ Linux duy nhất chạy **K3s single node**, cài bằng Ansible.
2. **Argo CD** trong cluster theo dõi repo; mọi thay đổi lên cluster đều đi qua Git (commit/PR).
3. CI không cần, và không có, chìa khóa vào cluster.

Ngoài phạm vi: nhiều node, HA, ingress ra Internet có domain + TLS, nhiều môi trường
(staging/production). Mục 9 ghi cách mở rộng.

## 2. Thiết kế DevOps của zalord

Đọc từ repo (`.github/workflows/`, `deploy/k8s/`, `.sops.yaml`, `docs/`):

| Phần | zalord làm gì |
| --- | --- |
| Hạ tầng | Lúc đầu: một VPS 8 GB chạy Docker Compose (`docs/infrastructure.md`). Sau: staging là K3s trên VPS, production là OKE (Kubernetes của Oracle) |
| CI (`ci-dev.yml`) | `dorny/paths-filter` tìm service nào đổi → test Java/Go của service đó → build image **arm64** và **amd64** trên hai runner tự host → gộp thành image multi-arch trên Docker Hub → ghi file "image manifest" (service → digest) làm artifact |
| Tag image | Commit SHA (bất biến) + tag kênh (`staging`, `main`, `prod`); tag git `v*` không có `-beta` → kênh `prod` |
| Manifest | `deploy/k8s/overlays/{dev,staging,prod}/`: YAML thuần, mỗi service một file config + secret + workload, có biến `${DOCKER_NAMESPACE}`, `${IMAGE_TAG}` |
| Secret | SOPS + age, **một khóa age riêng cho mỗi môi trường**, chỉ mã hóa `data`/`stringData` (`*-secret.enc.yaml`) |
| Deploy (CD) | **Push**: `deploy-staging-vps.yml` chạy khi CI trên nhánh `staging` xong (`workflow_run`); `deploy-production-oke.yml` chạy tay. Workflow giải mã SOPS, `envsubst`/`sed` thay image, `kubectl apply`, rồi `rollout restart` / `rollout status` |
| An toàn khi deploy | Kiểm tra image tồn tại trước khi apply (`PLAN-deploy-image-guard.md`, vì CI chỉ build service có đổi); deploy theo digest từ image manifest để **rollback chính xác** bằng `image_manifest_run_id` |
| Production | Kong Gateway + HTTPRoute, canary bằng cách nhân bản Deployment và chia % traffic, HPA |
| Quyền | `dev-deployer-rbac.yaml`: ServiceAccount `github-deployer` chỉ có quyền trong namespace của nó |
| Bí mật CI | Kubeconfig base64 và khóa age nằm trong GitHub Secrets |

Điểm mạnh nên giữ: image bất biến theo SHA/digest, mỗi môi trường một overlay, secret
mã hóa trong Git, quyền tối thiểu theo namespace, và bài học "đừng deploy image chưa tồn tại".

Điểm yếu của cách push mà GitOps giải quyết:

- GitHub phải giữ **kubeconfig** và **khóa giải mã secret** → lộ GitHub Secrets là lộ cluster.
- Cluster phải cho CI kết nối vào API server (cổng 6443 mở ra ngoài, hoặc runner tự host).
- Trạng thái thật nằm trong log workflow, không nằm trong Git: muốn biết "đang chạy image
  nào" phải tra ConfigMap `zalord-image-manifest` hoặc lịch sử Actions.
- Sửa tay bằng `kubectl` không bị phát hiện (drift). Workflow 500 dòng shell khó đọc, khó test.

## 3. Từ zalord sang GitOps: giữ, đổi, bỏ

| zalord | bloodcast (thiết kế này) | Lý do |
| --- | --- | --- |
| CI build theo service có đổi, multi-arch | **Một** image cho mọi service (`docker.yml`), có bản amd64 và arm64, build trên runner của GitHub | Repo chỉ có một codebase Python, một Dockerfile; máy chủ Oracle là arm64, các máy khác là amd64 |
| Tag SHA + kênh, deploy theo digest | Giữ: push `:<sha>` + `:main`; **Git ghim digest** trong `overlays/demo` | Digest bất biến; ghi trong Git nên rollback = `git revert` |
| Image manifest artifact | Bỏ: chính file `kustomization.yaml` trong Git là "image manifest" | Một nơi duy nhất, xem được bằng `git log` |
| `envsubst`/`sed` trên YAML | Kustomize (base + overlay), Argo CD tự render | Không cần template shell; `kubectl kustomize` cho ra đúng thứ Argo CD thấy |
| 3 overlay dev/staging/prod | 1 overlay `demo` | Một máy, RAM có hạn; MLflow + Prefect chạy hai lần là thừa cho khóa luận |
| Deploy workflow `kubectl apply` (push) | **Argo CD pull** từ Git; CI chỉ commit digest | CI không còn kubeconfig, cluster không cần mở 6443 |
| SOPS + age giải mã trong CI | **Sealed Secrets** giải mã trong cluster | Argo CD không có sẵn SOPS; Sealed Secrets giữ khóa riêng trong cluster, Git chỉ có bản mã hóa |
| Image guard trước apply | CI chỉ ghi digest sau khi push thành công + kiểm tra Kustomize render ra digest đó | Không bao giờ ghi vào Git một image chưa tồn tại |
| `rollout restart` sau mỗi deploy | Bỏ | Digest đổi → spec pod đổi → Kubernetes tự rolling update |
| RBAC `github-deployer` theo namespace | AppProject `bloodcast` chỉ cho deploy vào namespace `bloodcast` | Cùng ý "quyền tối thiểu", đặt ở phía Argo CD |
| Kong, canary, HPA | Bỏ | Một replica mỗi service, SQLite trên PVC không scale ngang được |
| VPN WireGuard nhiều nhà cloud (Ansible) | Bỏ, xem mục 8 | Single node |

## 4. Kiến trúc

### 4.1 Luồng thay đổi

```mermaid
flowchart LR
  dev[Push / merge PR vào main] --> ci[GitHub Actions: ci.yml test, docker.yml build + trivy]
  ci -->|push :sha, :main| ghcr[(GHCR)]
  ci -->|job promote: commit digest| git[(Repo Git: deploy/)]
  subgraph server[Máy chủ: K3s single node]
    argo[Argo CD] -->|mỗi 3 phút: so sánh + sync| ns[namespace bloodcast]
  end
  argo -->|pull SSH| git
  ns -->|pull image| ghcr
```

Mọi mũi tên vào máy chủ đều là kết nối **đi ra** từ máy chủ (Argo CD kéo Git, kubelet
kéo image). Không có gì từ bên ngoài phải kết nối vào, nên không cần mở cổng.

1. Code đổi (`src/**`, `configs/**`, `docker/**`...) → `docker.yml` build và quét lỗ hổng cho amd64 và
   arm64, rồi gộp hai bản thành một image có một digest chung.
2. Job `promote` (tắt mặc định, bật bằng biến repo `GITOPS_PROMOTE=true`) sửa dòng
   `digest:` trong `deploy/k8s/overlays/demo/kustomization.yaml` và commit
   `chore(infra): deploy image <sha> to demo`. Job bỏ qua build nếu `main` đã có thay đổi mới
   ảnh hưởng đến image. Nếu `main` đổi sau khi kiểm tra, Git từ chối push và có thể chạy lại job.
   Push bằng `GITHUB_TOKEN` không kích hoạt workflow khác nên không lặp vô hạn.
3. Argo CD thấy commit mới, render Kustomize, áp vào namespace `bloodcast`.
4. Đổi manifest (thêm tài nguyên, sửa RAM...) cũng chỉ là một PR sửa `deploy/`; job
   `deploy-config` trong `ci.yml` render Kustomize, kiểm tra schema bằng kubeconform và
   kiểm tra Ansible trước khi merge.

Vì sao CI commit vào Git thay vì dùng Argo CD Image Updater: ít thành phần hơn, và mọi lần
deploy đều hiện trong `git log` với digest cụ thể. Nếu `main` có branch protection chặn bot
push, đổi job này sang mở PR (ghi ở mục 9).

### 4.2 Cấu trúc thư mục

```
devops/ansible/              # Bước 0: cài K3s single node (mục 8)
deploy/
  argocd/
    install/                 # Argo CD v3.6.6 (install.yaml chính thức) + patch argocd-cm
    root.yaml                # Application gốc (App of Apps), apply tay MỘT lần
    apps/
      argocd.yaml            # Argo CD tự quản lý chính nó (nâng cấp = sửa phiên bản trong install/)
      sealed-secrets.yaml    # Helm chart sealed-secrets 2.22.0 → kube-system
      project-bloodcast.yaml # AppProject giới hạn quyền
      bloodcast.yaml         # Application chính → deploy/k8s/overlays/demo
  k8s/
    base/                    # Tương đương docker-compose.yml
    overlays/demo/           # Ghim image theo digest (CI sửa dòng này)
```

### 4.3 Workload trong namespace `bloodcast`

`base/` dịch 1–1 từ `docker-compose.yml`, giữ nguyên tên service (`mlflow`,
`prefect-server`, `api`, `prometheus`...) nên các file cấu hình Prometheus/Grafana trong
`docker/` dùng lại nguyên văn qua `configMapGenerator` (không chép đôi).

| Compose | Kubernetes | Ghi chú |
| --- | --- | --- |
| `mlflow`, `prefect-server` | Deployment + Service + PVC, sync-wave 0 | `strategy: Recreate` vì SQLite không chịu hai tiến trình cùng ghi |
| `bootstrap` (`restart: "no"`) | Job, Argo CD hook `Sync`, sync-wave 1 | Chạy sau khi wave 0 Healthy, trước wave 2; lệnh có `--if-empty` nên idempotent |
| `scheduler`, `api`, `dashboard` | Deployment, sync-wave 2 | Thay cho `depends_on: service_completed_successfully` |
| volume `ops-data` | PVC `ops-data` (ReadWriteOnce, local-path), sync-wave 1 | PVC tạo cùng Job bootstrap để `local-path` cấp volume khi pod đầu tiên được lên lịch. Scheduler (ghi) và API (chỉ đọc) gắn chung trên một node. |
| `./data/external/zenodo_procurement:ro` | `hostPath` `/srv/bloodcast/zenodo_procurement` | Dữ liệu không vào image (privacy guard); chép lên node một lần |
| `127.0.0.1:<port>` | Service ClusterIP + `kubectl port-forward` | Không có gì lộ ra Internet, giống cách compose chỉ bind 127.0.0.1 |
| `GRAFANA_ADMIN_PASSWORD` trong `.env` | Secret `grafana-admin` | Xem mục 5 |
| — | Secret `ghcr-pull` (`imagePullSecrets`) | Package GHCR riêng tư như repo |

Chú ý: `hostPath` và PVC dùng chung chỉ đúng vì có một node. Lên nhiều node phải đổi sang
lưu trữ dùng chung hoặc tải dữ liệu bằng init container (mục 9).

### 4.4 Argo CD

- **App of Apps**: chỉ `root.yaml` apply tay, mọi Application khác khai báo trong Git.
- **Tự quản lý**: Application `argocd` trỏ vào `deploy/argocd/install`, dùng
  `ServerSideApply=true` (CRD của Argo CD quá lớn cho client-side apply) và `prune: false`
  để lỡ xóa nhầm file thì Argo CD không tự gỡ chính nó.
- **AppProject `bloodcast`**: chỉ repo này, chỉ namespace `bloodcast`, tài nguyên cấp cluster
  duy nhất được tạo là `Namespace`. Các app nền tảng (argocd, sealed-secrets) dùng project
  `default` vì cần CRD và ClusterRole.
- **`automated: prune + selfHeal`** cho `bloodcast`: Git là nguồn duy nhất; sửa tay sẽ bị đưa về.
  Namespace và PVC dùng `Prune=false,Delete=false` để giữ dữ liệu và Secret khi gỡ Application.
- **`kustomize.buildOptions: --load-restrictor LoadRestrictionsNone`** trong `argocd-cm`: cho phép
  base đọc file trong `docker/`. CI render với cùng tham số.
- Polling mỗi 180 s thay cho webhook GitHub → không cần mở cổng vào cho Argo CD.
- Repo riêng tư nên Argo CD cần một **repository credential** (deploy key chỉ đọc). Đây là
  Secret duy nhất phải tạo trước khi có Argo CD (mục 6).

## 5. Secret

zalord commit `*-secret.enc.yaml` mã hóa bằng SOPS/age và giải mã trong CI. Với GitOps,
người giải mã phải là thứ chạy trong cluster. Hai lựa chọn:

| | SOPS + plugin KSOPS cho Argo CD | **Sealed Secrets** (chọn) |
| --- | --- | --- |
| Khóa giải mã nằm ở | Secret trong namespace `argocd` + mọi máy dev | Chỉ trong controller trong cluster |
| Cài đặt | Phải dựng lại image repo-server hoặc init container | Một Helm chart |
| Sửa secret | `sops file.enc.yaml` | `kubeseal` lại từ đầu (không đọc ngược được) |

Sealed Secrets đơn giản hơn cho người mới và Argo CD không cần plugin. Đổi lại: mất cluster
là mất khóa, nên **sao lưu khóa** một lần:

```bash
kubectl -n kube-system get secret -l sealedsecrets.bitnami.com/sealed-secrets-key -o yaml > sealed-secrets-key.backup.yaml
# Cất file này ngoài repo (trình quản lý mật khẩu). Không commit.
```

Secret ứng dụng cần: `grafana-admin` (key `password`) và `ghcr-pull` (loại docker-registry,
token GitHub chỉ có quyền `read:packages`). Tạo SealedSecret rồi commit vào
`deploy/k8s/overlays/demo/` (thêm vào `resources:`):

```bash
kubectl -n bloodcast create secret generic grafana-admin --from-literal=password='<mật khẩu>' \
  --dry-run=client -o yaml | kubeseal -o yaml > deploy/k8s/overlays/demo/grafana-admin.sealed.yaml
```

Chưa có SealedSecret trong PR này vì phải có cluster thật để lấy khóa công khai. Trong lúc
chờ, tạo hai Secret bằng `kubectl create secret` (mục 6): Argo CD không xóa tài nguyên không
nằm trong Git.

## 6. Cài lần đầu

```bash
# 0. Cài K3s (devops/ansible/README.md). Sau bước này có devops/ansible/kubeconfig.
cd devops/ansible && ./deploy && cd -
ssh -N -L 6443:127.0.0.1:6443 <admin>@<máy chủ> &
export KUBECONFIG=$PWD/devops/ansible/kubeconfig

# 1. Dữ liệu công khai Zenodo lên node (không nằm trong image, không nằm trong Git).
ssh <admin>@<máy chủ> 'sudo mkdir -p /srv/bloodcast && sudo chown $USER /srv/bloodcast'
scp -r data/external/zenodo_procurement <admin>@<máy chủ>:/srv/bloodcast/

# 2. Cài Argo CD lần đầu (lần sau Argo CD tự quản lý).
kubectl apply --server-side -k deploy/argocd/install
kubectl -n argocd rollout status deploy/argocd-repo-server

# 3. Cho Argo CD đọc repo riêng tư: tạo deploy key CHỈ ĐỌC trong GitHub (Settings → Deploy keys).
ssh-keygen -t ed25519 -N '' -f /tmp/argocd-deploy-key
kubectl -n argocd create secret generic repo-thesis \
  --from-literal=type=git \
  --from-literal=url=git@github.com:octguy/thesis-blood-demand-mlops.git \
  --from-file=sshPrivateKey=/tmp/argocd-deploy-key
kubectl -n argocd label secret repo-thesis argocd.argoproj.io/secret-type=repository
```

Thêm `/tmp/argocd-deploy-key.pub` vào Deploy keys của repo, không bật quyền ghi. `url` trong Secret
phải khớp `repoURL` của các Application và `sourceRepos` của AppProject; tất cả dùng dạng SSH
`git@github.com:octguy/thesis-blood-demand-mlops.git`.

```bash
# 4. Secret ứng dụng (tạm thời, trước khi có SealedSecret).
kubectl create namespace bloodcast
kubectl -n bloodcast create secret generic grafana-admin --from-literal=password='<mật khẩu>'
kubectl -n bloodcast create secret docker-registry ghcr-pull \
  --docker-server=ghcr.io --docker-username=<github user> --docker-password=<token read:packages>

# 5. Application gốc. Từ đây mọi thứ đi qua Git.
kubectl apply -n argocd -f deploy/argocd/root.yaml
```

Xem giao diện (mỗi lệnh một terminal, qua SSH tunnel ở trên):

```bash
kubectl -n argocd port-forward svc/argocd-server 8080:443      # https://localhost:8080, user admin
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
kubectl -n bloodcast port-forward svc/dashboard 8501:8501
kubectl -n bloodcast port-forward svc/grafana 3300:3000
kubectl -n bloodcast port-forward svc/mlflow 5000:5000
```

## 7. Vận hành hằng ngày

| Việc | Làm thế nào |
| --- | --- |
| Deploy code mới | Merge vào `main` → CI build → job promote commit digest → Argo CD sync (≤ 3 phút) |
| Đổi cấu hình (RAM, biến môi trường) | PR sửa `deploy/k8s/`; `deploy-config` kiểm tra; merge là xong |
| Rollback | `git revert <commit chore(infra): deploy image ...>` rồi push; Argo CD quay về digest cũ |
| Xem đang chạy bản nào | `git log -p deploy/k8s/overlays/demo/kustomization.yaml` hoặc giao diện Argo CD |
| Ai đó sửa tay bằng kubectl | selfHeal đưa về như Git; muốn thay đổi thật thì sửa Git |
| Nâng Argo CD | Sửa phiên bản trong `deploy/argocd/install/kustomization.yaml` |

Overlay demo bắt đầu với digest từ lần build thành công trên `main` tại commit `8f983a4`. Image đó
**chỉ có bản amd64**: trên máy chủ arm64, phải đổi sang digest của lần build đầu tiên có cả hai bản
(job `manifest` trong `docker.yml`) trước khi apply `root.yaml`.
Khi bật `GITOPS_PROMOTE=true`, lần deploy đầu tiên cũng có thể rollback bằng `git revert`
về digest đã được ghim trước đó.

## 8. Rút gọn Ansible: chỉ cài K3s single node

Bản trên `main` (commit `a66fad3`) cài cluster 1 control plane + 2 worker trên OCI, AWS và một
VPS Việt Nam, nối bằng WireGuard. Bản mới giữ đúng phần lõi:

1. Play kiểm tra đúng một host trong `server`, không có `agent`, rồi kiểm tra trạng thái UFW/firewalld.
2. `k3s.orchestration.site` (role chính thức k3s-ansible, giữ nguyên commit đã ghim) với
   `manage_firewall: false`, `api_endpoint: 127.0.0.1`.
3. Chờ node `Ready`.

Đã xóa (bảng chi tiết trong `devops/ansible/README.md`): toàn bộ WireGuard (kể cả chế độ đi
qua SSH), `cloud.yml` + `tasks/firewall-{oci,aws}.yml` gọi API cloud để mở UDP 51820, script
iptables cho cổng K3s trên interface VPN, `verify.yml` kiểm tra DNS/HTTP giữa từng cặp node,
play tạo tài khoản `deploy` có sudo không mật khẩu, biến `node-ip`/`flannel-iface`, collection
`oracle.oci`/`amazon.aws`.

**Lọc lưu lượng từ bên ngoài.** Firewall upstream chỉ cho mạng quản trị truy cập SSH. Người
dùng vào API qua SSH tunnel tới `127.0.0.1:6443`. K3s vẫn lắng nghe cổng 6443 trên các interface
của node để phục vụ pod. Playbook dừng khi phát hiện UFW hoặc firewalld đang hoạt động vì luật
host firewall có thể chặn lưu lượng từ pod vào host, ví dụ CoreDNS gọi API server. Thiết lập
firewall upstream trước khi tắt host firewall và chạy lại playbook.

**Vì sao bỏ tài khoản `deploy`.** Nó tiện khi quản lý nhiều máy, nhưng không cần để cài K3s:
Ansible SSH thẳng bằng tài khoản admin có sudo. Bớt một tài khoản `NOPASSWD: ALL` trên máy chủ
cũng là bớt một rủi ro.

## 9. Chưa chắc chắn và việc sau

- **Chưa chạy thử trên máy thật.** Đã kiểm tra: `ansible-playbook --syntax-check`, `ansible-lint`
  (profile production), `--list-tasks`, `kubectl kustomize` cho base/overlay/install, mô phỏng
  bước `sed` của job promote. Schema (kubeconform) chạy trong CI của PR.
- **Đường dẫn Kustomize ra ngoài thư mục** (`../../../docker/...`) cần `LoadRestrictionsNone`.
  Nếu muốn bỏ tùy chọn này, chuyển cấu hình Prometheus/Grafana vào `deploy/k8s/base/` và cho
  docker-compose đọc từ đó.
- **Branch protection**: nếu `main` chặn push trực tiếp, job promote phải mở PR thay vì push.
- **RAM**: các pod chạy lâu dài có tổng `requests` khoảng 2 GiB, `limits` khoảng 6,5 GiB (Job bootstrap thêm tới 2 GiB lúc chạy); Argo CD thêm khoảng 0,5–1 GiB.
  Máy 4 GB là sát, 8 GB thoải mái. Chưa đo thật.
- Mở rộng sau: thêm overlay `staging` (namespace riêng, theo dõi nhánh khác) như zalord; ingress
  Traefik + TLS khi cần cho người ngoài xem (khi đó mới mở 80/443 ở security group); tải dữ liệu
  Zenodo bằng init container thay cho `hostPath` nếu lên nhiều node.
