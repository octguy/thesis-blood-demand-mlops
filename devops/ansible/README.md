Run steps 0–3 in **Ubuntu on WSL**, the machine that will run Ansible.

### 0. Install pipx

```bash
sudo apt update && sudo apt install pipx
pipx ensurepath
```

Open a new WSL terminal so the updated `PATH` takes effect.

### 1. Install Ansible

```bash
pipx install --include-deps ansible
ansible --version
```

This also makes `ansible-galaxy` available. [Ansible installation guide](https://docs.ansible.com/projects/ansible/latest/installation_guide/intro_installation.html)

### 2. Install the K3s Ansible collection

```bash
pipx inject ansible netaddr
ansible-galaxy collection install git+https://github.com/k3s-io/k3s-ansible.git
```

`netaddr` is a Python dependency that goes into the same pipx environment as Ansible. [K3s Ansible requirements](https://github.com/k3s-io/k3s-ansible#system-requirements)

### 3. Create the SSH key pair

```bash
mkdir -p -m 700 ~/.ssh
ssh-keygen -t ed25519 -f ~/.ssh/thesis-k3s-ansible
```

If you already created a thesis key, use its filename throughout the guide. The private key stays in WSL.

### 4. Install the public key on each server

In **WSL**, display and copy the entire public-key line:

```bash
cat ~/.ssh/thesis-k3s-ansible.pub
```

On **each server**, sign in with your existing admin account. Create `deploy` if it does not exist:

```bash
id deploy >/dev/null 2>&1 || sudo useradd -m -s /bin/bash deploy
```

Grant sudo access using the group for that server’s OS:

- **Ubuntu or Debian** — `sudo usermod -aG sudo deploy`
- **Amazon Linux** — `sudo usermod -aG wheel deploy`

Then switch to `deploy` and open its authorized keys file:

```bash
sudo -iu deploy
mkdir -p -m 700 ~/.ssh
touch ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
vi ~/.ssh/authorized_keys
```

Add the public key on its own line and preserve any existing keys. [EC2 SSH user setup](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/managing-users.html)

Back in **WSL**, test each server by replacing `SERVER_ADDRESS` with its SSH address:

```bash
ssh -t -o IdentitiesOnly=yes -i ~/.ssh/thesis-k3s-ansible \
  deploy@SERVER_ADDRESS 'sudo id -un'
```

If sudo needs a password and `deploy` has none, set it from the server’s admin account with `sudo passwd deploy`, then retry. **Each server should print `root` before you run the Ansible preflight.**