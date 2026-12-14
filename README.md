# HY2 ISP Manager · v0.5.2

在 Linux VPS 上管理 Hysteria 2 直连和 ISP SOCKS5 全局节点。支持普通公网与 NAT 映射、自动申请证书、按节点设置混淆与端口跳跃。**已有节点只装管理器即可，不需要重建。**

> **服务器显示正常，电脑却连不上？** 先在电脑双击 [hy-check.cmd](#电脑自动检测与推荐端口)。工具用真正的 HY2 登录逐个测试已配置的固定端口；仅推荐已通过的端口，无需猜测或手改链接。

## 快速开始

**安装一次，以后输入 `hy`。** 非 root 用户用 `sudo hy`。输入数字后回车，`0` 返回或退出。确认操作输入 `1`，直接回车默认取消。老命令 `hy2m`、`hy2-manager` 仍可用。如果系统已占用 `hy`，安装器保留原命令，改用 `hy2m`。

**已下载完整包**：核对来源，在解压目录运行 `sha256sum -c SHA256SUMS`，通过后执行 `sudo bash install.sh`。

**在线安装**：先审查 [固定版本安装器](https://github.com/l62626266-maker/hy2-isp-manager/blob/04f2e44f881ba1b7c5f034b46779879768a182f3/install.sh)。在有 curl、Bash、Python 3.10+ 的目标服务器复制整行，下载成功后才执行。安装器校验管理器版本和 SHA256，再打开首页。这里只安装管理器，不自动安装或重启节点。

```bash
x=$(curl -qfsS https://raw.githubusercontent.com/l62626266-maker/hy2-isp-manager/04f2e44f881ba1b7c5f034b46779879768a182f3/install.sh) && sudo bash -c "$x"
```

| 首页 | 做什么 |
|---|---|
| 1 | 新机器首次安装；已有节点一次显示全部链接；安装中断但已有证书记录时补建直连 |
| 2 | 请求复制全部链接到本机剪贴板（终端需支持 OSC 52） |
| 3 | 选择普通、混淆、端口跳跃或两项都开，默认普通 |
| 4 | 高级管理，保留原来的 1–16 项 |
| 5 | 二维码、TXT、YAML、旧节点、指定端口等 |
| 6 | 看服务、混淆、跳跃、监听端口和导出端口，不显示密码 |
| 7 | 查看电脑实测方法（也可输入 `hy probe`），区分服务器状态和客户端可用性 |

- **新机器**：先做快照。准备好域名、DNS 和可用的 UDP 端口，首页选 1。普通公网和证书验证方式可按回车接受建议；域名、必要的凭据和实际映射仍需本人填写。
- **已有节点**：不要重装。先选 6 查看状态；选 7 查看电脑实测方法。默认端口不通时，可先复制推荐链接到 v2rayN 实测，再决定是否校正默认导出。不会自动重启节点或改防火墙。
- **只装管理器，不打开菜单**：在完整包目录执行 `sudo bash install.sh --install-only`。只用旧版的在线更新功能升级时不会自动创建新快捷命令，运行一次上面的安装器即可补齐。
- 安装器和摘要来自同一上游，不能代替独立签名。不要直接执行移动分支上的脚本。

### 固定提交预览或安装

在 Linux 上以 root 执行。先审查 [管理器源码](https://github.com/l62626266-maker/hy2-isp-manager/blob/c5d8c4d816ba2bb3afeea11c4eff91d059fe0656/hy2-manager)。保留 `mode=preview` 只打印版本和帮助；需要安装时改成 `mode=install`。两种模式都不替换 HY2 核心。

```bash
(
  mode=preview
  set -eu
  f=$(mktemp)
  trap 'rm -f -- "$f"' EXIT
  curl -qfsSL --proto '=https' --proto-redir '=https' --max-time 60 'https://raw.githubusercontent.com/l62626266-maker/hy2-isp-manager/c5d8c4d816ba2bb3afeea11c4eff91d059fe0656/hy2-manager' -o "$f"
  printf '%s  %s\n' '306ec9e641b7d03d8d95a16bd67be2edc2ff4ca71a8d1775c604d31aad6975f9' "$f" | sha256sum -c -
  bash -n "$f"
  if [ "$mode" = install ]; then
    bash "$f" install-self
    /usr/local/bin/hy2m version
  else
    bash "$f" version
    bash "$f" help
  fi
)
```

## 首页 1 和 5：一次导出全部节点

在自己的终端输入 **`hy` → 1 → 1**（或 `sudo hy export`，确认一次），按直连、isp1、isp2… 排列，每行一条。复制到 v2rayN，使用「从剪贴板导入批量 URL」。

| 菜单 | 命令 | 用途 |
|---|---|---|
| 5 → 1 | `hy2m export` 或 `hy2m show` | 一次显示所有托管节点，默认 v2rayN 格式 |
| 5 → 2 | `hy2m export --txt` | 保存到 `/root/hy2-export/hy2-all-v2rayn.txt`，每行一个链接 |
| 5 → 3 | `hy2m export direct --qr` | 单个节点链接和相同内容的二维码 |
| 5 → 4 | `hy2m export --format native` | 原生 HY2 多端口链接；加 `--txt` 可保存 |
| 5 → 5 | `hy2m export direct --format yaml` | 保存 `/root/hy2-export/client-direct.yaml`，原生客户端配置，含跳跃间隔、本地 SOCKS5 监听 127.0.0.1:10808 |
| 5 → 6 | 菜单操作 | 保留原先逐个查看、旧版兼容节点和二维码 |
| 5 → 7 | `hy2m export --copy` | 请求支持 OSC 52 的终端把所有链接写入本机剪贴板。需要终端允许写入；无效时改用 5 → 1 |
| 5 → 8 | `hy export direct --public-port 8443` | 只为本次导出指定一个已配置的固定公网 UDP 端口，不改变默认值。不可用于 NAT 或跳跃模式 |

- `direct` 可以换为 `isp1` 等托管节点 ID。不含本工具接管前的旧版兼容节点。批量导出遇到文件不全、配置冲突或中断记录时整批停止，不输出半份结果。
- 导出含凭据，每次必须在终端确认一次，不接受 `--yes`。请勿截图、上传或在共享终端操作。TXT 和 YAML 仅 root 可读，确认后覆盖同名文件。它们是快照，改设置后需重新导出；复制后注意剪贴板历史、云同步和终端日志。
- v2rayN 格式使用固定公网端口和 `mport` 范围。原生格式把范围放在地址的端口位置。启用混淆的链接才带 `obfs=salamander` 和独立密码。两种链接都不承诺能传递跳跃时间；请核对客户端的端口范围、核心支持及时间设置，需要精确间隔时请使用原生 YAML。

## 首页 3：每个节点单独选择传输模式

只有一个托管节点时自动选中。输入 1 普通、2 混淆、3 跳跃、4 两项都开。混淆密钥回车保留或生成，端口范围和间隔可接受建议值。命令行用 `sudo hy mode`，或选择下列**其中一条**。提交前显示影响范围，改变服务端配置会短暂重启该节点。

**旧配置**：状态读取实际配置，不把网络类型当成传输模式。支持识别无专用注释、缩进和字段符合规范的单段 Salamander 配置；旧链接恰好缺少两项混淆参数时，按配置在内存中补全。显示/复制不改原文件。部分缺失、参数冲突、重复字段或不支持的格式停止导出。替换或移除无标记混淆必须本人交互确认，不能用 `--yes`。状态显示不代表运行中已加载，仍要用真实客户端连接。

| 模式 | 示例（root） | 效果 |
|---|---|---|
| 普通 | `hy2m mode direct normal` | 关闭两项，保留原固定端口及原有双端口 |
| 混淆 | `hy2m mode direct obfs` | 开启 Salamander，关闭跳跃 |
| 跳跃 | `hy2m mode direct hop --range 20000-20099 --interval 30` | 开启端口跳跃，关闭混淆 |
| 两项开启 | `hy2m mode isp1 both --range 21000-21099 --interval 15` | 仅对 isp1 开启混淆和跳跃 |

1. **密钥**：首次开启混淆时随机生成，之后默认沿用。使用 `--new-key` 重新随机生成，或 `--custom-key` 隐藏输入两次（12–64 个英文、数字或 `._~!@#$^*-` 字符）。不要把密码写到命令行。切换混淆或换密码后，该节点所有旧客户端必须同步修改或重新导入。
2. **范围**：普通公网 VPS，Linux + nftables。选择 1024–65535 内连续 2–4096 个 UDP 端口，高于原主监听端口，避开原固定端口、其他节点和已占用的 UDP 端口。管理器检查本机占用和可识别的转发规则，不修改 SSH，不自动打开 UFW 或服务商安全组。HY2 自己维护范围转发。云端放行和客户端公网连通性需自行验证。NAT 映射不明确时不启用跳跃。
3. **间隔**：客户端控制，5–3600 秒，初始 30 秒。已开启时省略范围或间隔会保留原值。仅调整间隔不重启服务。两项功能均不保证降低延迟或提速。
4. **恢复**：更改前验证并保存该节点配置、登记和链接，写入后核对文件、服务进程及本机转发；需要重启时只重启所选节点。失败自动尝试恢复并复检。撤销上一次节点操作用 `hy2m restore direct`，不要和 `hy2m tune restore` 混用。更改固定端口前先关闭跳跃。关闭跳跃不会清理你在云平台手动添加的规则。

参考：[HY2 URI](https://v2.hysteria.network/zh/docs/developers/URI-Scheme/)、[端口跳跃](https://v2.hysteria.network/zh/docs/advanced/Port-Hopping/)、[v2rayN 导入字段](https://github.com/2dust/v2rayN/blob/master/v2rayN/ServiceLib/Handler/Fmt/Hysteria2Fmt.cs)。

## 常用命令（示例以 root 执行）

| 想做什么 | 命令 | 会发生什么 |
|---|---|---|
| 看节点状态、版本 | `hy2m status`、`hy2m version` | 不展示密码。 |
| 检查系统与安全 | `hy2m check` | 查看 OS、CPU、内存、虚拟化、接口、SSH 默认设置、证书、服务、待更新包和重启标记，不执行升级或重启。软件数以本机 APT 索引为准。 |
| 核对公网地址 | `hy2m env` / `hy2m env public` | 仅 public 查询 api.ipify.org；地址不同也可能是多出口，不自动假设 NAT 映射。 |
| 测出口 | `hy2m test` / `hy2m test speed` | 向 Google、Cloudflare 各请求两次 HTTPS 204；speed 额外从 Cloudflare 下载 2 MB 样本，可能产生流量费用。不是客户端到 VPS 的 QUIC 测速。 |
| 升级、回退 | `hy2m up core`、`hy2m back core` | 可将 core 换成 manager；省略目标时默认核心。只认正式发布。 |
| 网络优化 | `hy2m tune` | 交互菜单，非交互时仅预览。下文说明各模式。 |
| 增加 UDP 端口 | `hy2m port direct 8443` | 仅标准公网节点；保留原端口，更新导出端口。添加新监听会重启该节点，依赖 nftables；不代替安全组/UFW 放行。仅修正记录请用 sync-port。 |
| 修改节点密码 | `hy2m passwd direct` | 生成新的随机密码，不接受命令行传密码。旧客户端需重新导入，运行 `hy2m show` 并确认后查看。 |
| 查连接和流量 | `hy2m stats` | 默认关闭。用 `hy2m stats direct on` 开启、`hy2m stats direct off` 关闭，开关会重启这个节点。只查询该进程的回环接口，不展示用户或密钥。在线数是连接实例，TX/RX 是本次运行累计，不是账单。 |
| 恢复节点 | `hy2m restore direct` | 恢复上一次 mode、port、passwd、quic、stats 开关操作前的配置、记录和导出文件；有中断记录时优先恢复。不是整机恢复。 |
| 查看本机防火墙 | `hy2m firewall` | 查看 UFW、firewalld、nftables 和 IPv4 iptables 线索。不会自动启用、清空或切换防火墙。 |
| 维护 UFW | `hy2m firewall allow 8443` / `hy2m firewall remove 8443` | 只针对已启用的 UFW 和 UDP；只放行本工具节点已配置的端口，只删除本工具登记且标记为 hy2m 的规则。旧版无标记规则需人工处理。 |

上述 direct 也可替换为已存在的 isp1 等节点 ID。修改前请用 `hy2m backup` 另做整套配置备份。节点运维会先检查服务，写入后验证，失败则尝试回退并复检。只留一个上次操作快照；其他工具改动文件后，不盲目覆盖。不要同时进行安装、换 ISP、升级、证书部署和还原。连续更改可能触发 systemd 的启动次数限制（新建服务默认每分钟 5 次），这时请等待至少一分钟并先运行 `hy2m health`。

## 支持环境

- Debian 12 / 13
- Ubuntu 22.04 / 24.04 / 26.04（26.04 为适配目标，尚未完成全部安装验收）
- amd64 / arm64
- systemd
- root 权限

## 已有节点：只更新管理器

请解压可信来源的完整版本包，进入包含 `install.sh` 和 `hy2-manager` 的目录。先查看脚本，核对来自可信渠道的校验值，准备好 VPS 控制台。

```bash
bash -n install.sh && bash -n hy2-manager
sudo bash install.sh --install-only
sudo hy2-manager version
sudo hy2-manager health
sudo hy2-manager check-update
```

不要选“全新安装”。上述安装步骤只升级管理器；不会重装节点或重启 HY2，也不会替你把已有核心升级到 2.14.0。管理器备份在 `/opt/hy2-isp-manager/.hy2-manager-backups/`。已有自定义版管理器请先自行保留副本。需要 Python 3.10+、curl、Bash 和 systemd；更新功能仅支持标准安装路径。

## 首页 4 → 11：更新与恢复

| 操作 | 对应命令 | 注意事项 |
|---|---|---|
| 检查更新 | `sudo hy2-manager check-update` | 分别查询两个项目的正式 Release。不把证书守护器、草稿、预发布当成管理器更新。 |
| 一键更新核心 | `sudo hy2-manager upgrade core` | 默认须确认；只短暂重启之前运行的托管节点，所有共享核心的活动节点会短暂断线。 |
| 更新管理器 | `sudo hy2-manager upgrade manager` | 仅替换单文件管理器，不调用新安装脚本。退出旧菜单后重新运行。 |
| 回滚 | `sudo hy2-manager rollback core` 或 `sudo hy2-manager rollback manager` | 无需联网，将上个程序恢复，配置不变。 |
| 校正公开端口 | `sudo hy2-manager sync-port direct 8443` | 只适用于普通公网、已配置且已从外部验证的端口。不会修改监听、密钥、证书或防火墙。 |
| 本机检查 | `sudo hy2-manager health` | 进程、UDP、附加端口转发、证书剩余期限、私钥文件权限、续期定时器。 |

**核心更新不会修改节点配置。** 先核对系统架构和 GitHub 正式发布的 SHA256，再检查下载程序的版本。只接受新版；下载中服务状态变动则停止。程序先在同一文件系统暂存，再备份旧版、原子替换并连续三次检查。失败时尝试恢复旧版并复检。确认提示没有终端时默认拒绝；自动化明确加 `--yes` 才会跳过确认。不要与备份恢复、编辑节点、证书部署并行执行。

- 支持管理器生成的固定端口、逗号分隔双端口和附加的跳跃范围。多端口需要可核验的 nftables 入站转发规则；不自动接管手写混淆或手写跳跃配置。
- 备份分别放在程序旁的隐藏目录 `.hysteria-backups` 和 `.hy2-manager-backups`，不要随意删除。只有上次切换的指针可直接回滚；程序备份不能代替 VPS 快照。配置和证书仍由原有备份流程管理。
- 如果更新中断并提示 pending，先执行对应的回滚。若当前管理器无法启动，可从可信的本地发布包运行 `sudo bash ./hy2-manager rollback manager`。如果自动恢复也失败，应停止重试，用控制台检查服务及快照。
- 本地版本号高于 GitHub 已发布版本时，检查不会主动降级。新版本管理器必须在正式 tag 提供同版本 `install.sh` 和被其 SHA256 固定的 `hy2-manager`。校验值和文件来自同一上游，不替代独立的代码签名。

## 电脑自动检测与推荐端口

**如果只是想知道哪个端口能用，不必先改服务器。** 服务器只知道本机服务和监听是否正常，无法代替你电脑所在的网络。首页 7 是操作指引，实际检测在 Windows 上运行。

1. 下载 [hy-check-windows.zip](https://github.com/l62626266-maker/hy2-isp-manager/releases/download/v0.5.2/hy-check-windows.zip)，核对校验值，解压到自己信任的可写目录。完整包中也有 `scripts/hy-check.cmd` 和 `scripts/hy-check.ps1`。
2. 准备 Windows x64、PowerShell 7.4+、系统自带 OpenSSH 和 curl。使用你自己的 SSH 别名，先通过 Windows OpenSSH 核对 VPS 主机指纹、确认 root 密钥登录成功。工具不要求密码，不支持跳板、转发或自动信任陌生主机。
3. **双击 hy-check.cmd**，填写 SSH 别名，不填链接或密码。核对服务器后输入 **1**。默认检查直连节点。检查 ISP 节点可执行 `pwsh -NoProfile -File ./hy-check.ps1 -Server my-vps -Node isp1`，替换为你自己的别名和编号。
4. 首次使用会下载并校验 [官方 HY2 v2.14.0 Windows amd64](https://github.com/HyNetworks/hysteria/releases/download/app/v2.14.0/hysteria-windows-amd64.exe)（约 25 MB）。也可提前把这个文件放在脚本旁边。SHA256：`6ee18e99f826670a249ad20400c536900cb6fb5369237e30768df9032ac92d80`。其他版本或校验失败时不运行。
5. **先测系统线路**。若全部失败且存在唯一可区分的实体网卡，才询问是否另行直连复测。只在允许直接访问时输入 **1**。直连会让服务器看到直连来源，不代表 v2rayN 的 TUN 线路也能访问。不会修改路由、代理或网卡设置。
6. **复制和校正分开确认**。看到推荐结果后，关闭剪贴板历史和同步，按 **1** 复制链接，在 v2rayN 按 **Ctrl+V** 导入，选中新节点实测。保留旧节点作对照。只有在客户端确认可用后，再输入 **1** 校正默认导出；其他键跳过，不会自动改服务器。

### 如何判定

- 工具通过 SSH 取得当前节点的候选链接，只在内存中处理，使用当前密码、实际混淆设置和严格 TLS。通过本机回环转发，向 `www.gstatic.com/generate_204` 发起 HTTPS 请求，必要时改用 `cp.cloudflare.com/generate_204`。同一测试站连续两次返回 204 才算通过。时间是第二次 HTTPS 请求总耗时，不是线路延迟。
- 已配置且已核对的固定端口最多 8 个，当前默认端口优先。如果默认可用就保留，否则选第一个通过的候选；全部失败不推荐、不写回。没有候选时不猜端口、不探测额外范围。证书、混淆、认证、DNS、路由和测试站异常都可能导致失败。
- 例如服务配置为 `443,8443`，默认是 443：如果只有 8443 通过，复制的链接自动带 8443。校正只更新默认导出记录和基础链接，保留 443 和 8443 的监听，不重启节点。测试后配置、状态或基础链接已变化时拒绝写入，须重测。最近一次校正可用 `hy restore direct` 撤销。
- 只支持解析到唯一 IPv4 地址的托管节点。普通公网测试已登记的固定端口；NAT 仅测试登记的公网映射；跳跃节点须用原生客户端实测，工具不遍历跳跃范围。服务器 v0.5.1 仅兼容普通公网固定端口直连节点的实测与复制；工具内校正要求 v0.5.2。
- 所有诊断结果只代表本次网络。不会缓存“永久可用”状态，不会自动更新已导入的链接。开启或更换混淆后，旧链接不再匹配，请重新导入。没有 Windows 工具时，可在 VPS 首页 5 → 8 选择已配置端口单次导出，再在客户端做真连接测试。

### 手动核对双端口

例如服务配置已是 `listen: :443,8443`，但旧版管理器显示内外端口均为 443。先在 v2rayN 确认 8443 可以连接，再运行 `sudo hy2-manager sync-port direct 8443`。这会保留内部 443，只把已有记录和导出链接的公网端口改成 8443，二维码随之更新。不自动改远程客户端。对于 NAT，请先核对服务商的端口映射。 校正与节点运维共用最近一次快照；写入后会复核，失败尝试回滚。要撤销最近一次校正，可用 `hy restore direct`。已有 TXT、YAML 快照不随设置自动刷新。

**仅限没有混淆的节点**，还可用支持 QUIC 的 PowerShell 7.4+ 测试标准握手（替换成自己的域名）：

```powershell
./scripts/test-hy2.ps1 -ServerName node.example.com -Port 8443
```

默认使用正常网络路由。可用 `-Address` 指定 DNS 目标，仍严格校验域名；可选 `-LocalAddress` 指定本机测试源地址。此脚本仅验证未启用混淆的 QUIC 和 TLS 1.3，**不读取节点密码、不验证账号、也不代表出口可用**。最终用 v2rayN 真连接测试和实际应用验收；Tcping 不能验证 UDP。握手耗时、网页测试耗时和线路往返时间不是同一指标。

## 全新安装

在包含两个安装文件的目录运行 `sudo bash install.sh`，按菜单配置节点。首次安装默认使用 v2.14.0，按官方清单校验。已有用户请勿使用全新安装。

## 交互与失败恢复

- 端口、域名、IPv4、节点名称和 SOCKS5 字段格式错误会在当前字段重新询问；
- 端口占用或节点 ID 不存在时不会退出管理器；
- SOCKS5 测试失败可直接重新输入凭据；
- 文本终端输入 `:menu` 可取消当前操作并回到主菜单；
- 菜单动作在隔离子进程运行，深层错误不会把整个菜单退出到 root shell；
- 全新安装会以 root-only 断点文件保存域名、模式、公网 IP、证书方式和邮箱等非敏感进度；断点文件不保存 Cloudflare Token 或 SOCKS5 密码。DNS-01 成功续期仍需使用单独的 root-only Cloudflare 凭据文件。

## 首页 4：高级菜单（保留原编号）

```text
1. 全新安装
2. 创建/补建 HY2 直连节点
3. 添加 ISP SOCKS5 全局节点
4. 更换现有 ISP SOCKS5
5. 批量导出 / TXT / 二维码
6. 查看状态
7. 一键诊断
8. 删除指定节点
9. 备份当前配置
10. 卸载
11. 一键升级 / 回滚 / 校正端口
12. 系统环境与安全检查
13. 网络调优 / 恢复
14. 节点运维 / 统计 / 防火墙
15. 测试 VPS 出口延迟
16. 节点模式 / 混淆 / 端口跳跃
0. 返回首页
```

命令行方式：

```bash
sudo hy2-manager install
sudo hy2-manager create-direct
sudo hy2-manager add-isp
sudo hy2-manager replace-isp
sudo hy2-manager show
sudo hy2-manager status
sudo hy2-manager diagnose
sudo hy2-manager backup
sudo hy2-manager remove-node
sudo hy2-manager uninstall
```

节点依赖和显示规则：

- 支持“只有Direct”以及“Direct + 一个或多个ISP”；不支持ISP脱离Direct单独存在。
- 删除ISP只删除指定ISP，最后一个ISP删除后Direct继续显示和运行。
- 仍有ISP记录时禁止删除其依赖的Direct。
- `show`、`status` 和诊断不再把 `manager.env` 当作节点清单；即使旧版Direct没有管理器状态文件，也会通过 `/etc/hysteria/config.yaml` 和 `hysteria-server.service` 兼容显示。
- 兼容显示为只读，不会重建、重启或覆盖旧Direct服务。

## 普通 VPS 与 NAT VPS

普通 VPS 的内部监听端口和公网端口相同。

NAT VPS 会分别询问：

```text
VPS 内部 UDP 监听端口
服务商控制台的公网 UDP 端口
```

例如服务商控制台显示：

```text
公网 56777 → 内部 443（UDP 或 TCP/UDP）
```

则 HY2 在 VPS 内监听 `443/UDP`，v2rayN URI 使用公网端口 `56777`。脚本不能替你操作 VPS 服务商的端口映射控制台，但会明确显示需要添加的规则。

## 证书

### 普通公网 VPS

可使用 HTTP-01，需要：

```text
公网 TCP 80 → VPS 内部 TCP 80
```

### NAT VPS

如果无法获得公网 80，选择 Cloudflare DNS-01。需要输入一个仅具有目标 Zone 的 `Zone.DNS Edit` 权限的 API Token。Token 保存为：

```text
/etc/hy2-isp-manager/cloudflare.ini
```

权限为 `600 root:root`，Certbot 自动续期需要保留该文件。不要使用 Global API Key。

## 独立证书守护器

`hy2-cert-guard` 是同仓库中的独立工具，不加入 `hy2-manager` 菜单，也可以管理手工部署的 Hysteria 服务。

固定版本安装：

```bash
curl -fsSL https://raw.githubusercontent.com/l62626266-maker/hy2-isp-manager/cert-guard-v0.1.0/install-cert-guard.sh -o /tmp/install-cert-guard.sh
bash -n /tmp/install-cert-guard.sh
sudo bash /tmp/install-cert-guard.sh
```

常用命令：

```bash
hy2-cert-guard status
sudo hy2-cert-guard check
sudo hy2-cert-guard dry-run
hy2-cert-guard logs
```

它会安装每日 `systemd` timer、Certbot deploy hook 和 SSH 登录提示，检查证书有效期、证书/私钥匹配、部署证书一致性、Certbot timer、DNS、TCP 80、UFW、HY2 服务和 UDP 端口。续期成功后原子替换证书并重启登记服务；失败时自动恢复部署前证书并生成：

```text
/root/HY2-CERTIFICATE-ALERT.txt
```

非敏感状态保存在 `/var/lib/hy2-cert-guard/status`。旧 Hysteria deploy hooks 会先移动到 `/var/lib/hy2-cert-guard/legacy-hooks/<timestamp>/`，不会永久删除。`dry-run` 不使用 `--run-deploy-hooks`，不会把 Let’s Encrypt staging 证书部署到生产节点。

## 节点结构

### HY2 Direct

```text
客户端 → HY2 → VPS 直接出站
```

### HY2 ISP Full

```text
客户端 → HY2 → VPS → ISP SOCKS5 → 目标网站
```

ISP 节点配置只定义 SOCKS5 outbound，并使用该 outbound 匹配 `all`。配置中没有 direct fallback：正常情况下 ISP 失效时节点会失败，而不是主动改走 VPS 出口。

当前版本的“失败关闭”属于 **Hysteria 配置层保证**，尚未增加每节点独立 UID、network namespace 或 nftables 出站白名单，因此不把它宣传为内核级绝对隔离。强对抗场景应等待后续隔离版及数据包级实测。

如果 ISP SOCKS5 不支持 UDP，普通 TCP/HTTPS 网页通常仍可使用，但游戏、QUIC/HTTP3 或必须使用 UDP 的应用可能失败或回退 TCP。

## 敏感文件

```text
/etc/hy2-isp-manager/             管理状态
/etc/hysteria-hy2m/               HY2 配置和证书副本
/root/hy2-export/                 节点 URI
/root/hy2-manager-backups/        权限保护备份
```

状态和导出文件为 `600 root:root`；HY2 配置为 `640 root:hysteria`。SOCKS5 密码不会写入节点 URI，但必须保存在 root/hysteria 可读的服务端配置中。

不要把以下内容提交到 GitHub Issue：

- 完整 HY2 URI 或二维码；
- SOCKS5 地址、用户名和密码；
- Cloudflare Token；
- SSH 私钥或 root 密码。

## 网络调优与恢复

默认不修改内核参数、接口 MTU、Swap 或 SSH。受限容器由宿主机管理，拒绝写入网络调优参数。系统上已有的旧版调优文件不会被删除。可按以下顺序评估，不要一口气应用所有模式：

```bash
hy2m test speed                      # 建立出口基线，记下结果
hy2m tune smart --preview            # 只列出变化
hy2m tune smart                      # 再次列出变化，等待确认
hy2m test speed                      # 在尽量相同的条件下重测
hy2m tune restore                    # 撤回本工具本次主机改动
```

- `smart`：内存小于 2 GiB 时套接字缓冲上限目标 16 MiB，否则 32 MiB。`latency`：保守目标 16 MiB。`bandwidth`：按内存选 16/32/64 MiB，内存至少 1.5 GiB 时也考虑 TCP 读写上限。上限不是预分配；只提高不足的值，不降低已有的较大缓冲。
- 只有内核已提供 BBR、当前算法符合预期时才考虑 TCP BBR 和 fq 默认队列。不加载模块、不强改正在使用的网卡队列。默认队列可能要重新创建设备才生效。`env` 显示的是接口 MTU，不是端到端路径 MTU。
- 调优前保存 `/etc/hy2-isp-manager/tuning.json`，单独写入 `/etc/sysctl.d/99-z-hy2m-profile.conf`，失败尝试恢复原参数。更换模式或卸载前先运行 `hy2m tune restore`。发现运行值、文件被其他工具改动时先人工核对。
- **系统 TCP BBR 不等于 HY2 的 QUIC BBR。** 单节点执行 `hy2m quic direct smart`、`latency` 或 `bandwidth` 分别选标准、保守或激进预设，重启该节点。仅在实际使用 BBR 的方向生效，协商使用 Brutal 时不生效。撤销请用 `hy2m restore direct`，不是 `tune restore`。
- 不保证任何模式一定提速。实测应包含客户端 QUIC、真实业务和丢包情况。低延迟和大带宽是配置取向，不是测速承诺。

## 安全和回滚

- 全新安装固定 Hysteria `v2.14.0`，使用官方 `hashes.txt` 校验；后续升级仅在手动确认后使用正式 Release 的 SHA256。
- manager 的联网安装固定 Git tag，并校验内嵌 SHA256。
- 服务使用低权限 `hysteria` 账户和 systemd 沙箱。
- ISP 凭据隐藏输入。
- 服务启动失败会删除本次新节点。
- 更换 ISP 失败会恢复旧配置。
- 卸载不修改 SSH，也不删除 Let’s Encrypt 账户和恢复备份。

## 测试

70 项 Python 离线测试：`python3 -B tests/maintenance.py`、`python3 -B tests/operations.py` 和 `python3 -B tests/modes.py`。覆盖升级与回滚、主机和节点运维、模式切换、端口占用、密码校验、导出和敏感信息保护。

另有 35 项 Windows 工具离线检查：`pwsh -NoProfile -File tests/client-check.ps1`。覆盖候选端口校验、兼容模式、推荐顺序、取消操作与写回限制，不连接真实服务器。

其他测试：

```bash
bash tests/run.sh
shellcheck -x hy2-manager install.sh tests/run.sh
```

`tests/linux-lifecycle.sh` 和 `tests/transport-smoke.py` 仅供 GitHub 托管的一次性环境使用，不要在生产 VPS 运行。前者演练真实管理器 0.5.1 → 0.5.2 升级、回退与重复安装、节点恢复、核心升级与故障回退。后者使用独立网络命名空间、临时证书和真实 HY2 客户端/服务端，在回环地址验证四种配置、无标记混淆的双端口临时导出、代理数据往返及跳跃间隔后的通信，并用 .NET 校验 v2rayN 链接字段。这不等同于在具体版本的 v2rayN 图形界面上验收。

以下项目必须使用一次性 VPS 或快照进行真实集成测试：

- apt/systemd/UFW 生命周期；
- Let’s Encrypt HTTP-01/DNS-01 实际签发和续期；
- 公网 UDP 与 NAT 映射；
- v2rayN 真机连接；
- ISP 出口一致性和 UDP 能力；
- 不同系统/架构的完整首次安装、运维、重启和卸载。

## 已知限制

- 脚本无法自动修改 VPS 厂商控制台中的 NAT 映射或安全组。
- VPS 内部测试不能证明 NAT 公网 UDP 一定可达，必须从外部客户端测试。
- 当前 Beta 不提供公开订阅网页，避免节点凭据泄露。
- “中国网站走家庭网络、国外走节点”属于 v2rayN 本地规则，不可能由 VPS 服务端实现。

## License

MIT
