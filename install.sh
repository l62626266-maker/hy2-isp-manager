#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

readonly VERSION="v0.3.0"
readonly REPO="l62626266-maker/hy2-isp-manager"
readonly MANAGER_SHA256="2612a7ba1907a592834f4c6bfa0f77a0992b07d0652d48b505543df77372951d"

die() { printf '错误：%s\n' "$*" >&2; exit 1; }
[[ ${EUID:-$(id -u)} -eq 0 ]] || die "请使用 root 运行。"
for cmd in curl sha256sum mktemp install python3; do command -v "$cmd" >/dev/null 2>&1 || die "缺少命令：$cmd"; done

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT INT TERM

# Local repository execution is useful for review and development. Piped/release
# installation always downloads the immutable tagged manager and checks SHA-256.
script_dir=""
if [[ -n ${BASH_SOURCE[0]:-} && ${BASH_SOURCE[0]} != /dev/stdin && ${BASH_SOURCE[0]} != bash ]]; then
  if ! script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" 2>/dev/null && pwd); then script_dir=""; fi
fi
if [[ -n $script_dir && -f $script_dir/hy2-manager ]]; then
  install -m 700 "$script_dir/hy2-manager" "$tmp"
else
  url="https://raw.githubusercontent.com/$REPO/$VERSION/hy2-manager"
  curl -q -fsSL --proto '=https' --proto-redir '=https' --tlsv1.2 --retry 3 --connect-timeout 15 --max-time 90 "$url" -o "$tmp"
fi

# 同包的本地安装也必须通过与固定版本相同的校验。
actual=$(sha256sum "$tmp"); actual=${actual%% *}
[[ $actual == "$MANAGER_SHA256" ]] || die "hy2-manager SHA256 校验失败。"

bash -n "$tmp"
bash "$tmp" install-self
if [[ ${1:-} != --install-only ]]; then exec /usr/local/sbin/hy2-manager menu; fi
