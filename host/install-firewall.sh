#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
for tool in nft ss firewall-cmd systemctl python3; do
  command -v "$tool" >/dev/null || { echo "缺少宿主机依赖 $tool。请先从 Rocky 安装介质安装 nftables、iproute、firewalld 和 python3。"; exit 1; }
done
firewall-cmd --state
install -D -m 0755 firewall.py /usr/local/lib/python-runner-firewall/firewall.py
install -m 0644 python-runner-firewall.service /etc/systemd/system/python-runner-firewall.service
systemctl daemon-reload
systemctl enable python-runner-firewall.service
systemctl restart python-runner-firewall.service
