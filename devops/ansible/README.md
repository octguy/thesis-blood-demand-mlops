# Deploy a K3s cluster with 3+ nodes from WSL

The design supports one control-plane node and two or more workers.
Each worker initiates a WireGuard tunnel to the control node, which routes the private
network. K3s uses VXLAN inside the tunnels. Additional workers follow the same
pattern. The default is direct UDP. A worker that cannot receive UDP replies can
use the [SSH transport toggle](#6-use-ssh-transport-for-a-udp-blocked-worker).

The steps below use the OCI control node in the starting inventory of three
Linux VMs connected over SSH port 22. Inventory host `control` is the Oracle VM, `worker1` is AWS,
and `worker2` is the Vietnam VPS. See [Change the inventory](#5-change-the-inventory)
to add workers or select a different control node for a fresh cluster.

Nodes can mix Ubuntu 24.04 and Amazon Linux 2023. Ansible detects the host
package manager and installs the corresponding WireGuard and firewall tools.
Each node needs systemd and kernel support for WireGuard. For a distro with
different package names, set `vpn_host_packages` on its inventory entry to
the packages that provide `wg`, `wg-quick`, `iptables`, `iptables-restore`, and
`ping`.

## 0. Install the controller dependencies

In **Ubuntu on WSL**, from the repository root:

```bash
sudo apt update
sudo apt install -y curl git openssh-client python3-venv unzip
cd devops/ansible
python3 -m venv .venv
.venv/bin/python -m pip install 'ansible-core==2.21.7' 'boto3[crt]' oci netaddr
.venv/bin/ansible-galaxy collection install -r requirements.yml
```

The cloud modules run in this virtual environment. The requirements file pins
the Ansible collections, including the K3s role. The playbook calls the cloud APIs
through their Python SDKs. If you already installed both CLIs in WSL, check
that your shell can find them. AWS CLI 2.32.0 or later supports `aws login`:

```bash
oci --version
aws --version
```

Skip the installer for any CLI that passes its version check. If you just
installed a CLI and the command is missing, open a new WSL shell and check
that the installer's bin directory is on your `PATH`.

Install OCI CLI if needed:

```bash
bash -c "$(curl -L https://raw.githubusercontent.com/oracle/oci-cli/master/scripts/install/install.sh)"
```

Install AWS CLI v2 if needed:

```bash
curl -fsSL https://awscli.amazonaws.com/v2/install.sh | bash
```

[OCI CLI setup](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/cliinstall.htm) ·
[AWS CLI installation and signature verification](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)

## 1. Create the OCI API profile

Complete this step if any inventory host uses `provider: oci`.

1. Use an OCI IAM user with access to the compartment that owns the Oracle
   host's network. For an attached network security group, grant permissions to
   read it and update its rules. An OCI IAM policy of the form
   `Allow group <group> to manage network-security-groups in compartment <compartment>`
   covers the NSG operations used here. If using a subnet security list instead,
   use `manage security-lists` in that compartment. For an identity-domain group,
   qualify the group name as required by your tenancy.
2. Run `oci setup config` in WSL. Provide your user OCID,
   tenancy OCID, and the region that contains the VCN. Generate or select an API
   signing key. Upload its **public** PEM in the OCI Console under your user
   profile → **API Keys** → **Add API Key**. Keep the private PEM and
   `~/.oci/config` in WSL. Set `K3S_OCI_PROFILE` in `.env` to the section name
   in `~/.oci/config`, usually `DEFAULT` on first setup.
3. In the OCI Console, open **Compute → Instances → your VM → Attached VNICs**.
   Copy the OCID of an NSG attached to its VNIC. If the VNIC has no NSG, open
   its subnet and copy an attached **Security List** OCID. A rule added to a
   subnet security list applies to that subnet. If the OCI host is the control
   node, record its stable public IPv4 address.

Verify the profile can read the resource you selected. Replace `DEFAULT` if
you created a named profile.

```bash
oci network nsg rules list --profile DEFAULT --nsg-id '<ocid1.networksecuritygroup...>' --all
# If using a subnet security list instead:
oci network security-list get --profile DEFAULT --security-list-id '<ocid1.securitylist...>'
```

[OCI API signing keys and OCIDs](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/apisigningkey.htm)

## 2. Set up AWS access

Complete this step if any inventory host uses `provider: aws`. The starting
inventory uses AWS for a worker. If its security group already allows outbound
UDP 51820 to the control node, such as through an all-outbound rule, the deploy
only needs AWS read access.

### First-time setup with an IAM user

1. Open **IAM → User groups → Create group**. Name it `thesis-ansible`.
2. In **Permissions policies**, select both AWS-managed policies below and
   create the group. Clear the search filter between lookups.
   - [`SignInLocalDevelopmentAccess`](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/SignInLocalDevelopmentAccess.html)
     enables browser-based CLI sign-in.
   - [`AmazonEC2ReadOnlyAccess`](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AmazonEC2ReadOnlyAccess.html)
     lets Ansible inspect security groups. It includes other AWS read
     permissions. For narrower access, substitute a custom policy allowing
     only `ec2:DescribeSecurityGroups`.
3. Under **IAM → Users → Create user**, enable **AWS Management Console
   access**, add the user to `thesis-ansible`, and finish creating the user.
   If you already have a non-root IAM user with console access, add it to the
   group instead. No IAM access key is needed.
4. Open **EC2 → Instances → your instance → Security**. Record its region and
   the ID of an attached security group. Use the IAM user to sign in from WSL
   and test read access. Replace the region and group ID with your own.

   ```bash
   aws login --profile thesis --region '<region>'
   aws sts get-caller-identity --profile thesis
   aws ec2 describe-security-groups --profile thesis --region '<region>' --group-ids '<sg-...>'
   ```

   If the identity still shows an ARN ending in `:root`, use
   `aws logout --profile thesis`, sign out of the root browser session, and log
   in again as the IAM user. If WSL cannot launch the browser, add `--remote`
   to `aws login`.

If your organization already uses **IAM Identity Center**, use an assigned
permission set with equivalent EC2 read access. Configure the profile with
`aws configure sso --profile thesis`, then run `aws sso login --profile thesis`
and the same identity and security group checks.

In Step 3, put `K3S_AWS_PROFILE=thesis`, `K3S_AWS_REGION`, and
`K3S_AWS_GROUP_ID` in `.env`. Ansible reuses the profile’s temporary
credentials. If you installed plain `boto3` before using `aws login`, run
`.venv/bin/python -m pip install --upgrade 'boto3[crt]'` from `devops/ansible`.
Sign in again when the session expires.

[AWS CLI sign-in](https://docs.aws.amazon.com/signin/latest/userguide/command-line-sign-in.html) ·
[AWS SDK support for login credentials](https://docs.aws.amazon.com/sdkref/latest/guide/feature-login-credentials.html)

### If a WireGuard rule is missing

Either add the rule in **EC2 → Security Groups** and keep the deploy identity
read-only, or let Ansible add it by granting the action below on the target
security group ARN. Ansible preserves existing rules.

| AWS host role | Rule to allow | Permission for Ansible to add it |
| --- | --- | --- |
| Worker | Outbound UDP 51820 to the control node’s public IPv4 address | `ec2:AuthorizeSecurityGroupEgress` |
| Control node | Inbound UDP 51820 from each worker’s public egress IPv4 address | `ec2:AuthorizeSecurityGroupIngress` |

[EC2 permissions reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ec2.html)

## 3. Set up SSH and fill in the local inventory values

1. Load the existing admin SSH keys into your WSL agent. Skip `ssh-agent -s` if
   you already have a working agent. Repeat `ssh-add` for each distinct key.

   ```bash
   eval "$(ssh-agent -s)"
   ssh-add ~/.ssh/<existing-admin-key>
   ```

2. Create the dedicated deployment key, or reuse that key if you already have it.
   Load it into the same agent if it has a passphrase.

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/thesis-k3s-ansible
   ssh-add ~/.ssh/thesis-k3s-ansible
   ```

3. From `devops/ansible`, copy the example and edit the variables. If you have
   an existing `.env`, merge its address values into the new format.

   ```bash
   test -e .env || install -m 600 .env.example .env
   chmod 600 .env
   nano .env
   ```

   - Set `K3S_*_SSH` to the addresses WSL uses and `K3S_*_ADMIN` to the existing
     logins. The playbook creates `deploy`, adds the deployment public key, and
     configures passwordless sudo for that account.
   - Set `K3S_ORACLE_PUBLIC_IP` and each worker’s public **egress IPv4 CIDR**
     as `address/32`. Each worker can report its egress address with
     `curl -4fsS https://checkip.amazonaws.com`. Use the NAT egress address if
     the worker sends internet traffic through NAT.
   - Choose an unused private tunnel address for each node. The example uses
     `10.77.0.1`, `10.77.0.2`, and `10.77.0.3`. Check `ip -4 route` on
     each host and choose addresses outside its existing networks and the
     default K3s pod and service ranges, `10.42.0.0/16` and `10.43.0.0/16`.
   - Set **one** of `K3S_OCI_NSG_ID` and `K3S_OCI_SECURITY_LIST_ID`. Set the AWS
     region, profile, and existing security group ID. Store the cloud
     credentials in the profiles rather than in `.env`.

4. Check each node’s admin connection from WSL before the first run. Verify the
   host fingerprint against a trusted provider console or prior record when
   SSH prompts. Each command should print `root`.

   ```bash
   source ./.env
   ssh "$K3S_SERVER_ADMIN@$K3S_SERVER_SSH" 'sudo -n id -un'
   ssh "$K3S_WORKER1_ADMIN@$K3S_WORKER1_SSH" 'sudo -n id -un'
   ssh "$K3S_WORKER2_ADMIN@$K3S_WORKER2_SSH" 'sudo -n id -un'
   ```

   For an admin account that currently accepts only an SSH password, enroll
   its SSH key first with `ssh-copy-id -i ~/.ssh/<existing-admin-key>.pub <admin>@<host>`.
   If SSH reports `Permission denied (publickey)`, test with the private key
   that matches the public key installed for the **admin account**. For example,
   if you installed the deployment public key for the OCI admin:

   ```bash
   ssh -o IdentitiesOnly=yes -i "$K3S_DEPLOY_KEY" \
     "$K3S_SERVER_ADMIN@$K3S_SERVER_SSH" 'sudo -n id -un'
   ```

   If that works, run `ssh-add "$K3S_DEPLOY_KEY"` in the same WSL shell before
   deploying. The first Ansible play logs in as the existing admin and uses
   keys available to SSH. A key in `/home/deploy/.ssh/authorized_keys` permits
   login as `deploy`; it belongs in the admin account’s home directory as well
   only if you intend to use that key for the admin login.

   If the admin logins use the same sudo password, test with `ssh -t ... 'sudo
   id -un'` and use `./deploy --ask-become-pass` for the first run. For different
   sudo passwords, give Ansible per-host `ansible_become_password` values through
   encrypted host vars. The AWS and Vietnam hosts need outbound UDP 51820 to
   the control node through their network layers. Keep TCP 22 available from WSL.

## 4. Deploy and verify

From `devops/ansible`:

```bash
./deploy --syntax-check
./deploy
```

The command adds cloud firewall rules, bootstraps the deploy account, configures
the `wg-k3s` interface and its host firewall rules, verifies all tunnel paths,
and installs K3s. It waits for every expected node to become `Ready`, then creates temporary pods
to test Kubernetes DNS and HTTP in both directions between every pair of nodes.
It cleans up the probe namespace after verification. Each VM needs access to
their OS package repositories, K3s downloads, and Docker Hub for the probe image.

Rerun `./deploy` after correcting failures or changing configuration. The
playbook installs only missing cloud rules, reuses existing WireGuard keys, and
reapplies the tunnel configuration when it changes. If a worker's public IP
changes, update its `/32` and rerun. Remove the obsolete cloud rule separately
once the replacement is verified. OCI and AWS rules for other purposes are
preserved.

To inspect the result using SSH:

```bash
source ./.env
ssh -i "$K3S_DEPLOY_KEY" "deploy@$K3S_SERVER_SSH" 'sudo wg show wg-k3s && sudo k3s kubectl get nodes -o wide'
```

If a tunnel check fails, compare `sudo wg show wg-k3s` and `ip -4 route` on
all affected hosts. Check that the control node’s firewall permits UDP 51820
from the workers’ actual egress IPs. If the API or pod traffic checks fail,
inspect `sudo journalctl -u k3s` on the control node and
`sudo journalctl -u k3s-agent` on the workers. The playbook adds firewall access
for cluster traffic on `wg-k3s`. Existing public rules are retained, so check
that TCP 6443, TCP 10250, and UDP 8472 are restricted to the private cluster
network.

The WireGuard interface defaults to an MTU of 1420. The playbook checks that
packets at that size reach every peer before K3s starts. If the path drops
full-size packets, lower `wireguard_mtu` for the cluster in inventory. This
changes the tunnel MTU and leaves the physical interfaces alone.

Use a unique Linux hostname for every node. Existing K3s nodes must already be
registered under those names. Switching an existing cluster to the VPN changes
its node addresses and can restart K3s.

## 5. Change the inventory

Copy the starting inventory to a local file and select it in `.env`:

```bash
cp -n inventory.yml inventory.local.yml
# Add this line to .env
export K3S_INVENTORY=inventory.local.yml
```

Add workers under `agent.hosts`. For a fresh cluster, place whichever host
will run the K3s server and VPN hub under `server.hosts`. Keep exactly one server
and at least two agents. Changing the server on an existing cluster requires
a datastore migration.

Every host entry needs `ansible_host`, `admin_user`, `wireguard_ip`, and
`provider`. Use a different Linux hostname and private WireGuard address for
each host. The server entry also needs `wireguard_public_endpoint`, a stable
reachable public IPv4 address. Each agent entry needs
`wireguard_egress_cidr`, its public source address as a `/32`.

| Provider | Additional fields |
| --- | --- |
| `oci` | `oci_profile` and either `oci_nsg_id` or `oci_security_list_id` for an attached firewall resource |
| `aws` | `aws_profile`, `aws_region`, and `aws_group_id` for an attached security group |
| `self_managed` | Ensure the upstream network permits the required direction of UDP 51820. Ansible configures the Linux host firewall. |

For example, add a self-managed agent alongside the existing entries:

```yaml
worker3:
  provider: self_managed
  ansible_host: 192.0.2.13
  admin_user: ubuntu
  wireguard_ip: 10.77.0.4
  wireguard_egress_cidr: 192.0.2.13/32
```

Rerun `./deploy`. The playbooks build the VPN peers, forwarding rules, and
verification tests from the inventory.

## 6. Use SSH transport for a UDP-blocked worker

Direct UDP remains the default. If the Vietnam VPS cannot receive UDP replies,
set this in your local `.env` and rerun `./deploy`:

```bash
export K3S_VPS_WIREGUARD_TRANSPORT=ssh
```

For a custom inventory, set `wireguard_transport: ssh` on any agent that needs
it. Keep the agent’s public egress `/32` accurate because the hub restricts its
SSH tunnel key to that source. The worker must be able to initiate TCP to the
hub’s public SSH port, usually 22. Allow this on the hub’s provider and host
firewalls if needed. Both ends need `/dev/net/tun` and the hub must offer an
Ed25519 SSH host key.

Ansible uses a dedicated SSH account and a worker-generated key to carry that
worker’s WireGuard UDP inside a private point-to-point SSH tunnel. The existing
WireGuard and K3s addresses stay the same. The temporary transport addresses
come from `10.78.0.0/16` by default. If that range overlaps an existing
network, set `wireguard_ssh_network` to an unused private IPv4 `/16` or larger
in inventory. Workers using direct UDP continue to connect to port 51820.

To switch a worker back, set `wireguard_transport: udp` or restore
`K3S_VPS_WIREGUARD_TRANSPORT=udp` and rerun. To diagnose the SSH link, use
`sudo journalctl -u thesis-wg-ssh-worker` on that worker and
`sudo journalctl -u thesis-wg-ssh-hub` on the server. SSH carries the tunnel
over TCP, so latency under packet loss can be higher than with direct UDP.
