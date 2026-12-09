#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $(uname -m) == x86_64 ]] || { echo '需要 Linux x86_64'; exit 1; }
docker compose version >/dev/null
api=$(docker version --format '{{.Server.APIVersion}}')
[[ "$(printf '%s\n' 1.45 "$api" | sort -V | head -1)" == 1.45 ]] || { echo '卷子目录挂载需要 Docker Engine 26（API 1.45）或更新版本'; exit 1; }
umask 077
if [[ ! -s admin_password ]]; then
  if [[ -z "${ADMIN_USERNAME:-}" ]] && ! grep -qs '^ADMIN_USERNAME=' .env; then
    read -r -p '管理员账号（回车使用 admin）：' username
    username=${username:-admin}
    [[ "$username" =~ ^[a-zA-Z0-9_.-]{1,64}$ ]] || { echo '账号限 1–64 个字母、数字、点、横线或下划线'; exit 1; }
    printf '\nADMIN_USERNAME=%s\n' "$username" >> .env
  fi
  read -r -s -p '首次安装，请设置管理员密码（至少 12 个字符）：' password
  echo
  [[ ${#password} -ge 12 ]] || { echo '密码长度不足'; exit 1; }
  read -r -s -p '再次输入密码：' confirm
  echo
  [[ "$password" == "$confirm" ]] || { echo '两次密码不一致'; exit 1; }
  printf '%s\n' "$password" > admin_password
fi
chmod 600 admin_password
sha256sum -c SHA256SUMS
docker load -i images.tar
if command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; then
  bash host/install-firewall.sh
  docker compose -f compose.yaml -f host/compose.firewall.yaml up -d --pull never
else
  echo 'firewalld 未运行，面板将显示助手未连接。启用方式见 README。'
  docker compose up -d --pull never
fi
echo '请打开管理面板（默认 http://VM内网IP:8088）。启动状态可用 docker compose logs panel 查看。'
