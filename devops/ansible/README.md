# Cài K3s single node bằng Ansible

Thư mục này chỉ làm **một** việc: cài một cluster K3s có đúng một node (vừa là
control plane vừa chạy workload) lên một máy chủ Linux có SSH. Mọi thứ chạy
trên cluster sau đó (Argo CD, ứng dụng bloodcast) do GitOps quản lý, xem
[docs/notes/01-thiet-ke-gitops-argocd.md](../../docs/notes/01-thiet-ke-gitops-argocd.md).

| File | Vai trò |
| --- | --- |
| `inventory.yml` | Một host `node1` trong nhóm `server`, nhóm `agent` để trống |
| `group_vars/k3s_cluster.yml` | Phiên bản K3s, API chỉ ở `127.0.0.1`, tắt quản lý firewall |
| `bootstrap.yml` | Kiểm tra máy → gọi playbook `k3s.orchestration.site` → chờ node `Ready` |
| `requirements.yml` | Ghim role chính thức [k3s-ansible](https://github.com/k3s-io/k3s-ansible) và phụ thuộc |
| `deploy` | Gọi `ansible-playbook` với `.env` và virtualenv cục bộ |

## Yêu cầu máy chủ

- Ubuntu 22.04/24.04 hoặc distro được k3s-ansible hỗ trợ, có systemd.
- Một tài khoản SSH được bằng khóa và có `sudo`.
- Đi ra Internet được (tải K3s từ `get.k3s.io`/GitHub và image từ registry).
- **Không cần mở cổng nào ngoài SSH (22).** Xem mục [Vì sao không mở cổng](#vì-sao-không-mở-cổng).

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

## Vì sao không mở cổng

Trên một node duy nhất, mọi lưu lượng của K3s (API server ↔ kubelet, flannel,
pod ↔ pod) đi trong chính máy đó, không có node nào khác cần kết nối vào. Các
cổng mà bản nhiều node phải mở (6443 cho agent join, 8472/UDP cho VXLAN,
10250 cho kubelet, 51820/UDP cho WireGuard) đều không còn ai dùng.

- `kubectl` từ laptop: đi qua SSH tunnel tới `127.0.0.1:6443`, nên chỉ cần cổng 22.
- Argo CD: **kéo** (pull) Git và image từ bên trong cluster, chỉ cần đi ra.
- Xem giao diện (Argo CD, Grafana, dashboard): `kubectl port-forward` qua tunnel.

Vì vậy biến `manage_firewall: false` tắt phần mở cổng ufw/firewalld có sẵn trong
role. Nếu máy đang bật ufw hoặc firewalld, `bootstrap.yml` dừng sớm và báo lỗi:
host firewall chặn traffic từ pod tới chính host (ví dụ CoreDNS gọi API server).
Khi đó chọn một trong hai:

```bash
sudo ufw disable
# hoặc giữ ufw và cho phép dải pod/service mặc định của K3s:
sudo ufw allow from 10.42.0.0/16 to any
sudo ufw allow from 10.43.0.0/16 to any
```

Nếu sau này muốn mở ứng dụng ra Internet (Traefik ingress trên 80/443), mở hai
cổng đó ở security group của nhà cung cấp cloud. Việc này nằm ngoài phạm vi cài
cluster.

## Đã bỏ gì so với bản 3 node

Bản trước cài một cluster 3 node trên 2 nhà cung cấp cloud (OCI + AWS + VPS).
Những phần dưới đây chỉ cần khi có nhiều node nên đã xóa:

| Đã xóa | Từng làm gì | Vì sao không cần |
| --- | --- | --- |
| `wireguard.yml`, `tasks/wireguard-ssh.yml`, `templates/wireguard*` | Dựng VPN WireGuard (và tùy chọn chạy qua SSH) nối các node khác nhà mạng | Một node thì không có gì để nối |
| `cloud.yml`, `tasks/firewall-oci.yml`, `tasks/firewall-aws.yml` | Gọi API OCI/AWS để thêm luật security group cho UDP 51820 | Không có cổng nào cần mở (xem trên) |
| `templates/wireguard-firewall.sh.j2` | Luật iptables cho cổng K3s trên interface VPN | Cùng lý do |
| `verify.yml`, `templates/probe-pods.yml.j2` | Kiểm tra DNS + HTTP giữa pod trên mọi cặp node | Không còn cặp node; thay bằng một lệnh chờ node `Ready` |
| Play tạo tài khoản `deploy` + sudo không mật khẩu | Tài khoản riêng cho Ansible | Không cần để cài K3s; Ansible dùng thẳng tài khoản admin có sudo |
| `group_vars/all.yml`, `agent.yml`, `server.yml` | Biến cho VPN, MTU, `node-ip`/`flannel-iface` trên `wg-k3s` | K3s tự chọn interface mặc định |
| Collection `oracle.oci`, `amazon.aws`; Python `boto3`, `oci` | SDK cloud cho `cloud.yml` | Không còn gọi API cloud |

Bản cũ vẫn còn trong lịch sử git (commit `a66fad3`) nếu cần quay lại nhiều node.
