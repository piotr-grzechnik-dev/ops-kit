#!/usr/bin/env bash
set -euo pipefail
umask 077

DRY=0
SIM=''
SSH_KEY=''
SSH_CIDR=''
ZONE=Europe/Warsaw
CHANGES=0
usage() {
    echo 'Usage: provision.sh --ssh-key FILE --ssh-cidr CIDR [--timezone IANA] [--dry-run] [--simulate-root DIRECTORY]'
}
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run) DRY=1; shift ;;
        --ssh-key|--ssh-cidr|--timezone|--simulate-root)
            [[ $# -ge 2 ]] || { usage >&2; exit 2; }
            case "$1" in
                --ssh-key) SSH_KEY=$2 ;;
                --ssh-cidr) SSH_CIDR=$2 ;;
                --timezone) ZONE=$2 ;;
                --simulate-root) SIM=$2 ;;
            esac
            shift 2 ;;
        --help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done
[[ -f "$SSH_KEY" && -n "$SSH_CIDR" ]] || { usage >&2; exit 2; }
ssh-keygen -l -f "$SSH_KEY" >/dev/null 2>&1 || { echo 'A valid SSH public key is required.' >&2; exit 2; }
[[ $(wc -l < "$SSH_KEY" | tr -d ' ') == 1 ]] || { echo 'Use one public key with a final newline.' >&2; exit 2; }
grep -Eq '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp[0-9]+) ' "$SSH_KEY" || exit 2
python3 - "$SSH_CIDR" "$ZONE" "${SSH_CONNECTION:-}" <<'PY'
import ipaddress
import sys
from zoneinfo import ZoneInfo
network = ipaddress.ip_network(sys.argv[1], strict=False)
ZoneInfo(sys.argv[2])
if sys.argv[3]:
    peer, _, _, port = sys.argv[3].split()
    if ipaddress.ip_address(peer) not in network or port != '22':
        raise SystemExit('SSH CIDR must include the current SSH client; this kit assumes port 22.')
PY
SSH_CIDR=$(python3 - "$SSH_CIDR" <<'PY'
import ipaddress
import sys
network = ipaddress.ip_network(sys.argv[1], strict=False)
print(str(network.network_address) if network.prefixlen == network.max_prefixlen else str(network))
PY
)
if [[ -n "$SIM" ]]; then
    [[ "$SIM" == /* && "$SIM" != / && "$SIM" != */../* && "$SIM" != */.. ]] || exit 2
    [[ ! -L "$SIM" ]] || exit 2
else
    [[ $(id -u) == 0 ]] || { echo 'Run as root on Ubuntu 24.04, or use --simulate-root.' >&2; exit 2; }
    grep -qx 'ID=ubuntu' /etc/os-release
    grep -Eq '^VERSION_ID="?24\.04"?$' /etc/os-release
    [[ -z "${DOCKER_HOST:-}" ]] || { echo 'Remote Docker is unsupported.' >&2; exit 2; }
fi

path() { printf '%s%s' "$SIM" "$1"; }
change() {
    local label=$1
    shift
    printf 'CHANGE: %s\n' "$label"
    CHANGES=$((CHANGES + 1))
    if [[ "$DRY" == 0 ]]; then "$@"; fi
}
write_file() {
    local dest=$1 content=$2 mode=$3
    mkdir -p "$(dirname -- "$dest")"
    printf '%s\n' "$content" > "$dest"
    chmod "$mode" "$dest"
}
managed_file() {
    local dest content mode
    dest=$(path "$1"); content=$2; mode=$3
    if [[ ! -f "$dest" ]] || [[ $(cat "$dest") != "$content" ]]; then
        change "write $1" write_file "$dest" "$content" "$mode"
    elif ! python3 - "$dest" "$mode" <<'PY'
import os
import sys
sys.exit(0 if os.stat(sys.argv[1]).st_mode & 0o777 == int(sys.argv[2], 8) else 1)
PY
    then
        change "repair permissions $1" chmod "$mode" "$dest"
    fi
}
mark() { write_file "$(path "/var/lib/ops-kit/provision/$1")" 'done' 600; }
has_mark() { [[ -f "$(path "/var/lib/ops-kit/provision/$1")" ]]; }
base_ready() {
    has_mark base || return 1
    [[ -n "$SIM" ]] && return 0
    local packages
    packages=$(dpkg-query -W -f='${db:Status-Status}\n' ca-certificates curl ufw fail2ban python3 sqlite3 rclone unattended-upgrades util-linux openssh-server cron 2>/dev/null) || return 1
    if printf '%s\n' "$packages" | grep -v '^installed$' >/dev/null; then return 1; fi
    return 0
}
install_base() {
    if [[ -z "$SIM" ]]; then
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get upgrade -y
        DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl ufw fail2ban python3 sqlite3 rclone unattended-upgrades util-linux openssh-server cron
    fi
    mark base
}
if ! base_ready; then change 'install base packages and initial updates' install_base; fi

install_key() {
    if [[ -n "$SIM" ]]; then
        write_file "$(path /etc/apt/keyrings/docker.asc)" 'simulation: official Docker signing key' 644
    else
        install -m 0755 -d /etc/apt/keyrings
        curl --fail --silent --show-error --proto '=https' --tlsv1.2 https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc.tmp
        chmod 644 /etc/apt/keyrings/docker.asc.tmp
        mv /etc/apt/keyrings/docker.asc.tmp /etc/apt/keyrings/docker.asc
    fi
}
if [[ ! -s "$(path /etc/apt/keyrings/docker.asc)" ]]; then change 'install official Docker repository key' install_key; fi
ARCH=amd64
if [[ -z "$SIM" ]]; then ARCH=$(dpkg --print-architecture); fi
managed_file /etc/apt/sources.list.d/docker.sources "Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: $ARCH
Signed-By: /etc/apt/keyrings/docker.asc" 644
docker_ready() {
    if [[ -n "$SIM" ]]; then has_mark docker; return; fi
    command -v docker >/dev/null && docker compose version >/dev/null 2>&1 && dpkg-query -W docker-ce >/dev/null 2>&1
}
install_docker() {
    if [[ -z "$SIM" ]]; then
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    fi
    mark docker
}
if ! docker_ready; then change 'install Docker Engine and Compose plugin' install_docker; fi

user_ready() {
    if [[ -n "$SIM" ]]; then has_mark deploy; return; fi
    id deploy >/dev/null 2>&1 && id -nG deploy | tr ' ' '\n' | grep -qx docker
}
create_user() {
    if [[ -z "$SIM" ]]; then
        if ! id deploy >/dev/null 2>&1; then useradd --create-home --shell /bin/bash deploy; fi
        usermod -aG docker deploy
    fi
    mark deploy
}
if ! user_ready; then change 'ensure deploy user with Docker access (root-equivalent)' create_user; fi
KEY_TEXT=$(cat "$SSH_KEY")
KEY_DEST=$(path /home/deploy/.ssh/authorized_keys)
if [[ ! -f "$KEY_DEST" ]] || ! grep -Fxq "$KEY_TEXT" "$KEY_DEST"; then
    add_key() {
        mkdir -p "$(dirname -- "$KEY_DEST")"
        printf '%s\n' "$KEY_TEXT" >> "$KEY_DEST"
        chmod 700 "$(dirname -- "$KEY_DEST")"
        chmod 600 "$KEY_DEST"
        if [[ -z "$SIM" ]]; then chown -R deploy:deploy /home/deploy/.ssh; fi
    }
    change 'install deploy public key without replacing existing keys' add_key
fi
BEFORE=$CHANGES
managed_file /etc/ssh/sshd_config.d/00-ops-kit.conf 'PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password' 644
if [[ "$CHANGES" != "$BEFORE" && "$DRY" == 0 && -z "$SIM" ]]; then
    /usr/sbin/sshd -t
    /usr/sbin/sshd -T | grep -qx 'passwordauthentication no'
    /usr/sbin/sshd -T | grep -qx 'kbdinteractiveauthentication no'
    systemctl reload ssh
fi
BEFORE=$CHANGES
managed_file /etc/fail2ban/jail.d/ops-kit.local '[sshd]
enabled = true
backend = systemd
maxretry = 5
findtime = 10m
bantime = 1h' 644
if [[ "$CHANGES" != "$BEFORE" && "$DRY" == 0 && -z "$SIM" ]]; then systemctl restart fail2ban; fi
managed_file /etc/apt/apt.conf.d/20auto-upgrades 'APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";' 644

firewall_ready() {
    if [[ -n "$SIM" ]]; then [[ -f "$(path /var/lib/ops-kit/provision/firewall)" ]] && [[ $(cat "$(path /var/lib/ops-kit/provision/firewall)") == "$SSH_CIDR" ]]; return; fi
    command -v ufw >/dev/null || return 1
    ufw status verbose | grep -q '^Status: active' || return 1
    ufw status verbose | grep -q 'Default: deny (incoming), allow (outgoing)' || return 1
    local rules
    rules=$(ufw show added)
    if ! printf '%s\n' "$rules" | grep -Fqx "ufw allow from $SSH_CIDR to any port 22 proto tcp" &&
       ! printf '%s\n' "$rules" | grep -Fqx "ufw allow proto tcp from $SSH_CIDR to any port 22"; then return 1; fi
    ufw show added | grep -Fqx 'ufw allow 80/tcp' || return 1
    ufw show added | grep -Fqx 'ufw allow 443/tcp'
}
firewall_apply() {
    if [[ -z "$SIM" ]]; then
        ufw allow from "$SSH_CIDR" to any port 22 proto tcp
        ufw allow 80/tcp
        ufw allow 443/tcp
        ufw default deny incoming
        ufw default allow outgoing
        ufw --force enable
    fi
    write_file "$(path /var/lib/ops-kit/provision/firewall)" "$SSH_CIDR" 600
}
if ! firewall_ready; then change 'ensure UFW SSH CIDR and TCP 80/443; preserve other rules' firewall_apply; fi
CURRENT_ZONE=''
if [[ -n "$SIM" ]]; then
    if [[ -f "$(path /etc/timezone)" ]]; then CURRENT_ZONE=$(cat "$(path /etc/timezone)"); fi
else
    CURRENT_ZONE=$(timedatectl show -p Timezone --value)
fi
set_zone() {
    if [[ -n "$SIM" ]]; then write_file "$(path /etc/timezone)" "$ZONE" 644; else timedatectl set-timezone "$ZONE"; fi
}
if [[ "$CURRENT_ZONE" != "$ZONE" ]]; then change 'set timezone' set_zone; fi
for unit in docker fail2ban cron; do
    service_ready() {
        if [[ -n "$SIM" ]]; then has_mark "service-$unit"; else systemctl is-enabled --quiet "$unit" && systemctl is-active --quiet "$unit"; fi
    }
    service_start() {
        if [[ -z "$SIM" ]]; then systemctl enable --now "$unit"; fi
        mark "service-$unit"
    }
    if ! service_ready; then change "enable and start $unit" service_start; fi
done
printf 'Changes: %s (dry_run=%s; simulated=%s)\n' "$CHANGES" "$DRY" "$([[ -n "$SIM" ]] && echo yes || echo no)"
