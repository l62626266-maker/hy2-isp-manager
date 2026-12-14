#!/usr/bin/env bash
# Disposable hosted CI only. Never run on a VPS. Test node and statistics are loopback-only.
# shellcheck disable=SC1091,SC2034
set -Eeuo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted &&
   ${GITHUB_EVENT_NAME:-} == push && ${EUID} == 0 && $1 == --disposable ]] || exit 2
cd "$(dirname "$0")/.."
unit=hy2m-direct.service
for path in /opt/hy2-isp-manager /etc/hy2-isp-manager /etc/hysteria-hy2m /root/hy2-export \
            /etc/systemd/system/$unit /etc/systemd/system/$unit.d /var/lib/hysteria /usr/local/bin/hy2m /usr/local/bin/hy; do
  [[ ! -e $path && ! -L $path ]] || exit 3
done
if id hysteria >/dev/null 2>&1 || command -v hy >/dev/null; then exit 3; fi
# Bootstrap a real, hash-pinned v0.5.0, never a moving branch.
(
  previous=$(mktemp)
  trap 'rm -f -- "$previous"' EXIT
  curl -qfsSL --proto '=https' --proto-redir '=https' --retry 2 --max-time 45 \
    'https://raw.githubusercontent.com/l62626266-maker/hy2-isp-manager/3ea6e01c75dfd67ee330649f4fb7a4d5895e0f13/hy2-manager' -o "$previous"
  printf '%s  %s\n' '91ecfb55c9a86b2698fbd6f74ea4cbe29df0dd53e1d8fb06c4acccebdf2b1b29' "$previous" | sha256sum -c -
  bash "$previous" install-self
)
cli=/usr/local/bin/hy2m
[[ $($cli version) == 0.5.0 && ! -e /usr/local/bin/hy ]]
export HY2M_SOURCE_ONLY=1 HY2M_HYSTERIA_VERSION=v2.12.2
# shellcheck source=../hy2-manager
source ./hy2-manager
unset HY2M_SOURCE_ONLY
trap 'systemctl stop "$unit" 2>/dev/null || true; cleanup' EXIT
ensure_layout
install_hysteria
openssl req -x509 -newkey rsa:2048 -nodes -days 35 -subj '/CN=example.invalid' \
  -addext 'subjectAltName=DNS:example.invalid' -keyout "$TLS_DIR/privkey.pem" \
  -out "$TLS_DIR/fullchain.pem" >/dev/null 2>&1
chgrp hysteria "$TLS_DIR"/*.pem
chmod 640 "$TLS_DIR"/*.pem
cfg=$HYSTERIA_DIR/direct.yaml
uri=$EXPORT_DIR/hy2-direct.txt
key=$(openssl rand -hex 24)
write_common_config 38445 "$key" >"$cfg"
chgrp hysteria "$cfg"; chmod 640 "$cfg"
printf 'hysteria2://%s@example.invalid:38445/?sni=example.invalid&insecure=0#test\n' "$key" >"$uri"
unset key
save_node direct direct HY2-Direct 38445 38445 "$unit" "$cfg" "$uri" normal
# Render each restart's configuration with an explicit loopback bind, never expose a proxy port.
write_service "$unit" 'HY2 test only' /var/lib/hysteria/fixture.yaml
cat >"$HYSTERIA_DIR/loopback.awk" <<'AWK'
/^listen: :38445$/ { $0="listen: 127.0.0.1:38445"; ok++ }
{ print >"/var/lib/hysteria/fixture.yaml" }
END { if (ok!=1) exit 1 }
AWK
chgrp hysteria "$HYSTERIA_DIR/loopback.awk"; chmod 640 "$HYSTERIA_DIR/loopback.awk"
mkdir "/etc/systemd/system/$unit.d"
cat >"/etc/systemd/system/$unit.d/local.conf" <<EOF
[Service]
ExecStartPre=/usr/bin/awk -f $HYSTERIA_DIR/loopback.awk $cfg
UMask=0077
Restart=no
EOF
systemctl daemon-reload
systemctl start "$unit"
sleep 2
$cli health
pid=$(systemctl show "$unit" -p MainPID --value)
# Remote bootstrap path: no installer directory, so it must fetch the pinned manager and check its hash.
installer=$(<install.sh)
bash -c "$installer" installer --install-only
cli=/usr/local/bin/hy
[[ -L $cli && $(readlink -f "$cli") == /opt/hy2-isp-manager/hy2-manager ]]
[[ $(/usr/local/bin/hy2m version) == "$($cli version)" && $($cli version) == 0.5.1 ]]
$cli env >/dev/null
$cli back manager --yes
[[ $($cli version) == 0.5.0 ]]
bash install.sh --install-only
bash install.sh --install-only
[[ $($cli version) == 0.5.1 && $(systemctl show "$unit" -p MainPID --value) == "$pid" ]]
printf '%s\n' 'Manager 0.5.0 -> 0.5.1 -> 0.5.0 -> 0.5.1, repeat install and same PID passed.'
# Install an independently hash-checked second release into the fixture's staging directory.
(
  export HY2M_SOURCE_ONLY=1 HY2M_HYSTERIA_VERSION=v2.14.0 HY2M_HYSTERIA_BIN="$APP_DIR/candidate/hysteria"
  bash -c 'source ./hy2-manager; install_hysteria'
)
python3 -I -B - <<'PY'
from pathlib import Path
from types import ModuleType
m = ModuleType('fixture')
text = Path('/opt/hy2-isp-manager/hy2-manager').read_text(encoding='utf-8')
exec(compile(text.split("<<'HY2_UPDATE_PY'\n",1)[1].split('\nHY2_UPDATE_PY\n',1)[0], 'installed', 'exec'),vars(m))
old = m.TARGET['core']
assert m.version('core',old)=='v2.12.2'
candidate = m.APP/'candidate/hysteria'
# Replace only the release lookup/transport: both binaries are already verified and local.
m.release = lambda kind: ('v2.14.0',{})
m.source = lambda *args: (str(candidate), m.digest(candidate))
m.fetch = m.shutil.copyfile
m.switch('core','upgrade',True)
assert m.version('core',old)=='v2.14.0' and m.healthy(m.units())
PY
$cli stats direct on --yes
$cli stats direct | grep -q '在线 0'
$cli stats direct off --yes
# A real unit allows five starts per minute. These independent cases intentionally
# run back-to-back; reset only this healthy fixture's counter between test groups.
$cli health
systemctl reset-failed "$unit"
previous=$(sha256sum "$uri")
$cli passwd direct --yes
[[ $(sha256sum "$uri") != "$previous" ]]
$cli restore direct --yes
[[ $(sha256sum "$uri") == "$previous" ]]
$cli quic direct latency --yes
$cli restore direct --yes
$cli health
systemctl reset-failed "$unit"
# Check the real installed CLI, guarded export and rollback for this node.
$cli mode direct obfs --yes
grep -qx '  type: salamander' "$cfg"
$cli status | grep -F '混淆 开启（Salamander）' >/dev/null
if $cli export --yes >/dev/null 2>&1; then exit 1; fi
$cli restore direct --yes
[[ $(sha256sum "$uri") == "$previous" ]]
$cli health
systemctl reset-failed "$unit"
$cli back core --yes
$cli health
python3 -I -B - <<'PY'
from pathlib import Path
from types import ModuleType
m = ModuleType('fixture')
text = Path('/opt/hy2-isp-manager/hy2-manager').read_text(encoding='utf-8')
exec(compile(text.split("<<'HY2_UPDATE_PY'\n",1)[1].split('\nHY2_UPDATE_PY\n',1)[0], 'installed', 'exec'),vars(m))
old = m.TARGET['core']
assert m.version('core',old)=='v2.12.2'
# Failure injection right at the swap boundary; the normal CLI has no such option.
fail = old.parent/'bad-fixture'
m.shutil.copy2('/usr/bin/false',fail)
try:
    m.swap('core',fail,m.units())
except m.Problem as e:
    assert '已恢复原程序' in str(e)
else:
    raise AssertionError('expected failed service')
assert m.version('core',old)=='v2.12.2' and m.healthy(m.units())
PY
$cli health
printf 'Disposable systemd lifecycle passed.\n'
