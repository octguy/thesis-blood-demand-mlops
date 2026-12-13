# Cài K3s single node bằng Ansible

Thư mục này chỉ làm **một** việc: cài một cluster K3s có đúng một node (vừa là
control plane vừa chạy workload) lên một máy chủ Linux có SSH. Mọi thứ chạy
trên cluster sau đó (Argo CD, ứng dụng bloodcast) do GitOps quản lý, xem
[docs/notes/01-thiet-ke-gitops-argocd.md](../../docs/notes/01-thiet-ke-gitops-argocd.md).

| File | Vai trò |
| --- | --- |
| `inventory.yml` | Một host `node1` trong nhóm `server`, nhóm `agent` để trống |
| `group_vars/k3s_cluster.yml` | Phiên bản K3s, kubeconfig qua `127.0.0.1`, tắt quản lý firewall |
| `bootstrap.yml` | Kiểm tra máy → gọi playbook `k3s.orchestration.site` → chờ node `Ready` |
| `requirements.yml` | Ghim role chính thức [k3s-ansible](https://github.com/k3s-io/k3s-ansible) và phụ thuộc |
| `deploy` | Gọi `ansible-playbook` với `.env` và virtualenv cục bộ |

## Yêu cầu máy chủ

- Ubuntu 22.04/24.04 hoặc distro được k3s-ansible hỗ trợ, có systemd.
- Một tài khoản SSH được bằng khóa và có `sudo`.
- Đi ra Internet được (tải K3s từ `get.k3s.io`/GitHub và image từ registry).
- **Firewall upstream (security group hoặc firewall của nhà cung cấp) chỉ cho phép SSH (22) từ mạng quản trị.** Áp dụng cho cả IPv4 và IPv6 trước khi chạy playbook. Xem mục [Lọc lưu lượng từ bên ngoài](#lọc-lưu-lượng-từ-bên-ngoài).

## Chạy

Trên máy điều khiển (Linux, macOS hoặc WSL), từ thư mục này:

```bash
python3 -m venv .venv
.venv/bin/pip install 'ansible-core==2.21.7' netaddr
.venv/bin/ansible-galaxy collection install -r requirements.yml
cp .env.example .env    # rồi sửa địa chỉ máy chủ và tài khoản
./deploy --syntax-check
./deploy
```

(`netaddr` cần cho filter `ansible.utils.ipwrap` mà role k3s dùng.)

Kết thúc, file `kubeconfig` nằm cạnh `inventory.yml` (git bỏ qua). Dùng nó từ
laptop qua SSH tunnel:

```bash
source .env
ssh -N -L 6443:127.0.0.1:6443 "$K3S_SERVER_ADMIN@$K3S_SERVER_SSH" &
KUBECONFIG=$PWD/kubeconfig kubectl get nodes
```

Hoặc SSH vào máy chủ rồi dùng `sudo k3s kubectl get nodes`.

Chạy lại `./deploy` an toàn: role chỉ đổi những gì khác cấu hình. Gỡ K3s:
`ansible-playbook -i inventory.yml k3s.orchestration.reset`.

## Lọc lưu lượng từ bên ngoài

Trên một node, lưu lượng giữa API server, kubelet và các pod nằm trong máy.
API K3s mặc định lắng nghe trên các interface của node, cổng 6443. Địa chỉ
`127.0.0.1` trong kubeconfig dùng cho SSH tunnel. Chặn kết nối trực tiếp từ
bên ngoài tới 6443, 10250, 8472/UDP và các cổng K3s khác ở firewall upstream.

- `kubectl` từ laptop: đi qua SSH tunnel tới `127.0.0.1:6443`, nên chỉ cần cổng 22.
- Argo CD: **kéo** (pull) Git và image từ bên trong cluster, chỉ cần đi ra.
- Xem giao diện (Argo CD, Grafana, dashboard): `kubectl port-forward` qua tunnel.

Playbook dùng `manage_firewall: false` và dừng khi phát hiện UFW hoặc firewalld
đang hoạt động. Luật mặc định của host firewall có thể chặn lưu lượng từ pod
tới host, ví dụ CoreDNS gọi API server. Chỉ tắt host firewall và chạy lại sau
khi đã xác nhận firewall upstream chỉ cho mạng quản trị truy cập SSH.

Nếu sau này muốn mở ứng dụng ra Internet (Traefik ingress trên 80/443), mở hai
cổng đó ở security group của nhà cung cấp cloud. Việc này nằm ngoài phạm vi cài
cluster.

## Đã bỏ gì so với bản 3 node

Bản trước cài một cluster 3 node trên 2 nhà cung cấp cloud (OCI + AWS + VPS).
Những phần dưới đây chỉ cần khi có nhiều node nên đã xóa:

| Đã xóa | Từng làm gì | Vì sao không cần |
| --- | --- | --- |
| `wireguard.yml`, `tasks/wireguard-ssh.yml`, `templates/wireguard*` | Dựng VPN WireGuard (và tùy chọn chạy qua SSH) nối các node khác nhà mạng | Một node thì không có gì để nối |
| `cloud.yml`, `tasks/firewall-oci.yml`, `tasks/firewall-aws.yml` | Gọi API OCI/AWS để thêm luật security group cho UDP 51820 | Firewall upstream chỉ cần cho phép SSH quản trị |
| `templates/wireguard-firewall.sh.j2` | Luật iptables cho cổng K3s trên interface VPN | Cùng lý do |
| `verify.yml`, `templates/probe-pods.yml.j2` | Kiểm tra DNS + HTTP giữa pod trên mọi cặp node | Không còn cặp node; thay bằng một lệnh chờ node `Ready` |
| Play tạo tài khoản `deploy` + sudo không mật khẩu | Tài khoản riêng cho Ansible | Không cần để cài K3s; Ansible dùng thẳng tài khoản admin có sudo |
| `group_vars/all.yml`, `agent.yml`, `server.yml` | Biến cho VPN, MTU, `node-ip`/`flannel-iface` trên `wg-k3s` | K3s tự chọn interface mặc định |
| Collection `oracle.oci`, `amazon.aws`; Python `boto3`, `oci` | SDK cloud cho `cloud.yml` | Không còn gọi API cloud |

Bản cũ vẫn còn trong lịch sử git (commit `a66fad3`) nếu cần quay lại nhiều node.
