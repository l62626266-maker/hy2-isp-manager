#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

readonly VERSION="v0.5.1"
readonly MANAGER_REF="3ba48bf85927b6faf036a713aeb76161b075a9fb"
readonly REPO="l62626266-maker/hy2-isp-manager"
readonly MANAGER_SHA256="671a884ed3cbb00b11192f92e684a76876437c53af108f640fc3810b590807b5"

die() { printf '错误：%s\n' "$*" >&2; exit 1; }
[[ ${EUID:-$(id -u)} -eq 0 ]] || die "请使用 root 运行。"
for cmd in curl sha256sum mktemp install python3; do command -v "$cmd" >/dev/null 2>&1 || die "缺少命令：$cmd"; done

[[ $# -eq 0 || ( $# -eq 1 && $1 == --install-only ) ]] || die "用法：bash install.sh [--install-only]"
python3 -I -B -c 'import sys; sys.exit(sys.version_info < (3, 10))' || die "需要 Python 3.10 或更新版本。"
tmp=$(mktemp)
trap 'rm -f -- "$tmp"' EXIT
trap 'exit 130' INT TERM HUP

# Local repository execution is useful for review and development. Piped/release
# installation downloads a fixed commit and verifies the exact manager bytes.
script_dir=""
if [[ -n ${BASH_SOURCE[0]:-} && ${BASH_SOURCE[0]} != /dev/stdin && ${BASH_SOURCE[0]} != bash ]]; then
  if ! script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" 2>/dev/null && pwd); then script_dir=""; fi
fi
if [[ -n $script_dir && -f $script_dir/hy2-manager ]]; then
  install -m 700 "$script_dir/hy2-manager" "$tmp"
else
  url="https://raw.githubusercontent.com/$REPO/$MANAGER_REF/hy2-manager"
  curl -q -fsSL --proto '=https' --proto-redir '=https' --tlsv1.2 --retry 3 --connect-timeout 15 --max-time 90 "$url" -o "$tmp"
fi

# 同包的本地安装也必须通过与固定版本相同的校验。
actual=$(sha256sum "$tmp"); actual=${actual%% *}
[[ $actual == "$MANAGER_SHA256" ]] || die "hy2-manager SHA256 校验失败。"

bash -n "$tmp"
[[ v$(bash "$tmp" version) == "$VERSION" ]] || die "管理器版本不符。"
bash "$tmp" install-self
rm -f -- "$tmp"
trap - EXIT
if [[ ${1:-} != --install-only ]]; then exec /usr/local/bin/hy2m menu; fi
