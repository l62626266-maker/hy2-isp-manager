#Requires -Version 7.4
<#
.SYNOPSIS
在自己的 Windows 电脑上，以真实 HY2 登录及 HTTPS 204 请求验证托管节点。
使用已核对主机密钥的 Windows OpenSSH 别名。只对已配置的固定公网端口逐个测试。
.EXAMPLE
./hy-check.ps1 -Server my-vps -Node direct
#>
[CmdletBinding()]
param([string]$Server='', [string]$Node='direct')
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$DebugPreference=$VerbosePreference='SilentlyContinue'
$ClientDigest='6ee18e99f826670a249ad20400c536900cb6fb5369237e30768df9032ac92d80'
$ClientName='hysteria-windows-amd64.exe'
$Manager='/usr/local/bin/hy2m'
$SshOptions=@('-o','BatchMode=yes','-o','UpdateHostKeys=no','-o','StrictHostKeyChecking=yes',
    '-o','ClearAllForwardings=yes','-o','ForwardAgent=no','-o','ForwardX11=no','-o','ControlMaster=no',
    '-o','PermitLocalCommand=no','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-o','LogLevel=ERROR')

function Get-NativeTool([string]$Name,[string]$Suffix) {
    $tools=@(Get-Command $Name -CommandType Application -All | Where-Object { $_.Source.EndsWith($Suffix,[StringComparison]::OrdinalIgnoreCase) })
    if (!$tools.Count) { throw 'tools' }
    return $tools[0].Source
}

function Assert-Client([string]$Path) {
    $file=Get-Item -LiteralPath $Path -Force
    if ($file.PSIsContainer -or $file.LinkType -or $file.Length -ne 25683968 -or
        (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ne $ClientDigest) { throw 'digest' }
}

function Get-Client([string]$Curl) {
    $path=Join-Path $PSScriptRoot $ClientName
    if (!(Test-Path -LiteralPath $path)) {
        $temp=Join-Path $PSScriptRoot ([guid]::NewGuid().ToString('N')+'.part')
        try {
            Write-Host '首次使用：下载官方 Hysteria v2.14.0 客户端（约 25 MB），核对 SHA256 后才能运行。'
            $url="https://github.com/HyNetworks/hysteria/releases/download/app/v2.14.0/$ClientName"
            & $Curl -qfsSL --proto '=https' --proto-redir '=https' --max-time 75 --max-filesize 25683968 -o $temp $url 2>$null
            if ($LASTEXITCODE -ne 0) { throw 'download' }
            Assert-Client $temp
            [IO.File]::Move($temp,$path)
        } finally { [IO.File]::Delete($temp) }
    }
    Assert-Client $path
    return $path
}

function Start-PrivateProcess([string]$File,[string[]]$Arguments) {
    $si=[Diagnostics.ProcessStartInfo]::new()
    $si.FileName=$File
    $si.WorkingDirectory=$PSScriptRoot
    $si.UseShellExecute=$false
    $si.CreateNoWindow=$true
    $si.RedirectStandardInput=$si.RedirectStandardError=$si.RedirectStandardOutput=$true
    $si.StandardInputEncoding=$si.StandardOutputEncoding=$si.StandardErrorEncoding=[Text.UTF8Encoding]::new($false)
    foreach ($item in $Arguments) { $si.ArgumentList.Add($item) }
    return [Diagnostics.Process]::Start($si)
}

function Stop-PrivateProcess($Process) {
    if ($null -eq $Process) { return }
    try {
        if (!$Process.HasExited) { $Process.Kill($true); $null=$Process.WaitForExit(3000) }
    } finally { $Process.Dispose() }
}

function Assert-Input([string]$AliasName,[string]$Id) {
    if ($AliasName -cnotmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,126}\z' -or
        $Id -cnotmatch '^(direct|isp[1-9][0-9]{0,5})\z') { throw 'input' }
}

function Get-SshTarget([string]$Ssh,[string]$AliasName) {
    Assert-Input $AliasName 'direct'
    $info=@(& $Ssh @SshOptions -G $AliasName 2>$null)
    $remote=@($info -cmatch '^hostname [A-Za-z0-9][A-Za-z0-9.-]+$')
    if ($LASTEXITCODE -ne 0 -or $info -cnotcontains 'user root' -or $remote.Count -ne 1 -or
        ($info -match '^(proxyjump|proxycommand|remotecommand) (?!none$)')) { throw 'ssh-target' }
    return $remote[0].Substring(9)
}

function Invoke-Manager([string]$Ssh,[string]$AliasName,[string]$Command,[string]$Confirmation='') {
    # An interactive 1 is passed only for the operation just approved by the user.
    $tty=if ($Confirmation -ceq '1') { '-tt' } else { '-T' }
    $proc=Start-PrivateProcess $Ssh ($SshOptions+@($tty,$AliasName,"$Manager $Command"))
    try {
        $out=$proc.StandardOutput.ReadToEndAsync()
        $err=$proc.StandardError.ReadToEndAsync()
        if ($tty -eq '-tt') { $proc.StandardInput.Write("1`n"); $proc.StandardInput.Flush() }
        else { $proc.StandardInput.Close() }
        if (!$proc.WaitForExit(26000)) { throw 'ssh' }
        $raw=$out.GetAwaiter().GetResult()
        if ($proc.ExitCode -ne 0) {
            if ($raw -match '跳跃节点') { throw 'hopping' }
            if ($raw -match '重新检测') { throw 'stale' }
            if ($Command -like 'sync-port *') { throw 'sync' }
            if ($Command -like 'export *') { throw 'export' }
            throw 'ssh'
        }
        if ($raw.Length -gt 65536) { throw 'format' }
        return $raw.Replace("`r",'')
    } finally { Stop-PrivateProcess $proc }
}

function Read-Offer([string]$Link) {
    # Reject non-canonical URIs, weak TLS, hop ranges and unknown query keys before starting a client.
    $pattern='^hysteria2://([0-9a-f]{48})@([a-z0-9.-]{1,253}):([1-9][0-9]{0,4})/\?sni=\2&insecure=0(?:&obfs=salamander&obfs-password=((?:[A-Za-z0-9._~-]|%[0-9A-F]{2}){12,64}))?#[A-Za-z0-9._-]+\z'
    $match=[regex]::Match($Link,$pattern)
    if (!$match.Success) { throw 'format' }
    $domain=$match.Groups[2].Value
    $port=[int]$match.Groups[3].Value
    $key=[Uri]::UnescapeDataString($match.Groups[4].Value)
    if ([Uri]::CheckHostName($domain) -ne [UriHostNameType]::Dns -or $domain -notmatch '\.' -or $port -gt 65535 -or
        ($key -and $key -cnotmatch '^[A-Za-z0-9._~!@#$^*-]{12,64}\z')) { throw 'format' }
    return [pscustomobject]@{Domain=$domain; Port=$port; Auth=$match.Groups[1].Value; Key=$key; Link=$Link}
}

function Read-Offers([string]$Response) {
    $headers=[regex]::Matches($Response,'(?m)^HY2CHECK/1 ([a-f0-9]{64}) ([1-8])$')
    $lines=@($Response.Split("`n") -cmatch '^hysteria2://')
    if ($headers.Count -ne 1 -or $lines.Count -ne [int]$headers[0].Groups[2].Value) { throw 'format' }
    $items=@(foreach ($line in $lines) { Read-Offer $line })
    $first=$items[0]
    $ports=@()
    foreach ($obj in $items) {
        if ($ports -contains $obj.Port -or $obj.Link -cne $first.Link.Replace(":$($first.Port)/",":$($obj.Port)/")) { throw 'format' }
        $ports+=$obj.Port
    }
    return [pscustomobject]@{Items=$items;State=$headers[0].Groups[1].Value}
}

function Read-LegacyOffers([string]$Status,[string]$Response) {
    # Compatibility strictly limited to a v0.5.1 managed Direct node on a normal public VPS.
    $normal=[regex]::Matches($Status,'(?m)^网络类型: 普通公网 VPS$')
    $row=[regex]::Matches($Status,'(?m)^HY2-Direct +active=active +enabled=\S+ +内部/公网 UDP=(\d+)/(\d+)\n  配置：混淆 (?:开启（Salamander）|关闭) ｜ 端口跳跃 关闭\n(?:  服务端 UDP=([0-9,]+)；默认导出=(\d+)。[^\n]*\n)?')
    $lines=@($Response.Split("`n") -cmatch '^hysteria2://')
    if ($normal.Count -ne 1 -or $row.Count -ne 1 -or $lines.Count -ne 1) { throw 'legacy' }
    $first=Read-Offer $lines[0]
    $g=$row[0].Groups
    if ($g[2].Value -cne [string]$first.Port) { throw 'legacy' }
    $ports=@($g[1].Value)
    if ($g[3].Success) {
        $ports=@($g[3].Value.Split(','))
        if ($g[4].Value -cne [string]$first.Port) { throw 'legacy' }
    }
    if ($ports.Count -gt 8 -or $ports -notcontains [string]$first.Port -or $ports -notcontains $g[1].Value -or
        @($ports | Select-Object -Unique).Count -ne $ports.Count) { throw 'legacy' }
    $items=@($first)
    foreach ($port in $ports) {
        if ($port -cnotmatch '^[1-9][0-9]{0,4}$' -or [int]$port -gt 65535) { throw 'legacy' }
        if ([int]$port -ne $first.Port) { $items+=Read-Offer $first.Link.Replace(":$($first.Port)/",":$port/") }
    }
    return [pscustomobject]@{Items=$items;State=''}
}

function Get-Offers([string]$Ssh,[string]$AliasName,[string]$Id,[string]$Consent) {
    Assert-Input $AliasName $Id
    if ($Consent -cne '1') { throw 'consent' }
    $version=(Invoke-Manager $Ssh $AliasName 'version').Trim()
    if ($version -ceq '0.5.1' -and $Id -ceq 'direct') {
        $status=Invoke-Manager $Ssh $AliasName 'status'
        $text=Invoke-Manager $Ssh $AliasName 'export direct' $Consent
        return Read-LegacyOffers $status $text
    }
    if ($version -notmatch '^\d+\.\d+\.\d+$' -or [version]$version -lt [version]'0.5.2') { throw 'version' }
    $text=Invoke-Manager $Ssh $AliasName "export $Id --candidates" $Consent
    return Read-Offers $text
}

function Get-DirectAdapter([Net.IPAddress]$Remote,[int]$Port) {
    $physical=@([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object {
        $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -in ('Ethernet','Wireless80211') -and
        $_.GetIPProperties().GatewayAddresses.Count -gt 0 -and $_.Description -notmatch 'TUN|Virtual|VPN|Hyper-V|TAP|WireGuard'
    })
    if ($physical.Count -ne 1) { return $null }
    $properties=$physical[0].GetIPProperties()
    $ips=@($properties.UnicastAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' })
    if ($ips.Count -ne 1) { return $null }
    if ($Remote) {
        # UDP connect chooses the default interface without transmitting a payload.
        $route=[Net.Sockets.UdpClient]::new()
        try {
            $route.Connect($Remote,$Port)
            if ($route.Client.LocalEndPoint.Address.Equals($ips[0].Address)) { return $null }
        } catch { return $null } finally { $route.Dispose() }
    }
    return [pscustomobject]@{Address=$ips[0].Address; Index=$properties.GetIPv4Properties().Index}
}

function Start-DirectRelay([Net.IPAddress]$Address,[int]$Port,$Adapter) {
    # Optional diagnostic for VPN/TUN routes. Only two local sockets for one approved remote endpoint.
    $local=$wan=$runner=$null
    try {
        $local=[Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new([Net.IPAddress]::Loopback,0))
        $wan=[Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new($Adapter.Address,0))
        # Windows IP_UNICAST_IF takes the interface index in network byte order.
        $wan.Client.SetSocketOption([Net.Sockets.SocketOptionLevel]::IP,[Net.Sockets.SocketOptionName]31,
            [Net.IPAddress]::HostToNetworkOrder([int]$Adapter.Index))
        $wan.Connect($Address,$Port)
        $runner=[powershell]::Create()
        $worker={
            param($a,$b)
            $peer=$null
            $end=[DateTime]::UtcNow.AddSeconds(50)
            while ([DateTime]::UtcNow -lt $end) {
                if (!$a.Available -and !$b.Available) { [Threading.Thread]::Sleep(2); continue }
                foreach ($sock in @($a,$b)) {
                    if (!$sock.Available) { continue }
                    $from=[Net.IPEndPoint]::new([Net.IPAddress]::Any,0)
                    try {
                        $bytes=$sock.Receive([ref]$from)
                        if ($sock -eq $a) {
                            if (!$peer) { $peer=$from }
                            if ($peer.Equals($from)) { $null=$b.Send($bytes,$bytes.Length) }
                        } elseif ($peer) { $null=$a.Send($bytes,$bytes.Length,$peer) }
                    } catch { break }
                }
            }
        }
        $null=$runner.AddScript($worker.ToString()).AddArgument($local).AddArgument($wan)
        $job=$runner.BeginInvoke()
        return [pscustomobject]@{Local=$local;Wan=$wan;Runner=$runner;Job=$job;Port=$local.Client.LocalEndPoint.Port}
    } catch {
        foreach ($item in @($runner,$local,$wan)) { if ($null -ne $item) { $item.Dispose() } }
        throw 'adapter'
    }
}

function Stop-DirectRelay($Relay) {
    if ($null -ne $Relay) {
        try { $Relay.Runner.Stop() } finally { $Relay.Local.Dispose();$Relay.Wan.Dispose();$Relay.Runner.Dispose() }
    }
}

function Invoke-204([string]$Curl,[string]$Site,[int]$LocalPort) {
    $url="https://$Site/generate_204"
    $reply=& $Curl -q -s --max-time 5 --noproxy '*' --proto '=https' --connect-to "${Site}:443:127.0.0.1:$LocalPort" -o NUL -w '%{http_code} %{time_total}' $url 2>$null
    if ($LASTEXITCODE -eq 0 -and $reply -match '^204 ([0-9]+[.][0-9]+)$') {
        return [int][math]::Round([double]::Parse($Matches[1],[Globalization.CultureInfo]::InvariantCulture)*1000)
    }
    return -1
}

function New-Result([int]$Port,[string]$Reason,[int]$Millis=-1) {
    return [pscustomobject]@{Port=$Port;Ok=($Millis -ge 0);Millis=$Millis;Reason=$Reason}
}

function Test-HyEndpoint($Offer,[Net.IPAddress]$Address,[string]$Client,[string]$Curl,$Adapter) {
    $app=$pipe=$relay=$null
    $reserved=@()
    $port=$Offer.Port
    try {
        $endpoint="${Address}:$port"
        if ($null -ne $Adapter) {
            $relay=Start-DirectRelay $Address $port $Adapter
            $endpoint="127.0.0.1:$($relay.Port)"
        }
        $sites=@('www.gstatic.com','cp.cloudflare.com')
        $forwards=@()
        $locals=@()
        foreach ($site in $sites) {
            $probe=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,0)
            $probe.Start(); $reserved+=$probe
            $locals+=$probe.LocalEndpoint.Port
            $forwards+=@{listen="127.0.0.1:$($probe.LocalEndpoint.Port)";remote="${site}:443"}
        }
        $cfg=@{server=$endpoint;auth=$Offer.Auth;tls=@{sni=$Offer.Domain;insecure=$false};tcpForwarding=$forwards}
        if ($Offer.Key) { $cfg.obfs=@{type='salamander';salamander=@{password=$Offer.Key}} }
        # No secret config files, command-line credentials, environment variables or client log files.
        $pipeName='hy2-check-'+[guid]::NewGuid().ToString('N')+'.yaml'
        $pipe=[IO.Pipes.NamedPipeServerStream]::new($pipeName,[IO.Pipes.PipeDirection]::Out,1,[IO.Pipes.PipeTransmissionMode]::Byte,
            ([IO.Pipes.PipeOptions]::Asynchronous -bor [IO.Pipes.PipeOptions]::CurrentUserOnly))
        $waiting=$pipe.WaitForConnectionAsync()
        Assert-Client $Client
        $app=Start-PrivateProcess $Client @('client','-c',('\\.\pipe\'+$pipeName))
        $app.StandardInput.Close()
        $logs=$app.StandardError.ReadToEndAsync(); $out=$app.StandardOutput.ReadToEndAsync()
        if (!$waiting.Wait(4500)) { return New-Result $port '本机客户端未启动' }
        foreach ($item in $reserved) { $item.Stop() }
        $bytes=[Text.Encoding]::UTF8.GetBytes(($cfg | ConvertTo-Json -Depth 6 -Compress))
        try { $pipe.Write($bytes,0,$bytes.Length) } finally { [Array]::Clear($bytes,0,$bytes.Length);$pipe.Dispose() }
        $ready=$false
        for ($i=0;$i -lt 100;$i++) {
            if ($app.HasExited) { break }
            $open=@([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | Where-Object {
                $_.Port -in $locals -and $_.Address.Equals([Net.IPAddress]::Loopback)
            })
            if ($open.Count -eq 2) { $ready=$true;break }
            Start-Sleep -Milliseconds 100
        }
        if (!$ready) {
            $reason='握手未完成，检查线路、端口和混淆'
            if ($app.HasExited) {
                $msg=$logs.Result+$out.Result
                if ($msg -match 'x509|certificate') { $reason='证书或域名不匹配' }
                elseif ($msg -match 'authentication failed|unauthorized') { $reason='认证失败' }
                elseif ($msg -match 'invalid config|failed to read|address already in use') { $reason='本机客户端启动失败' }
            }
            return New-Result $port $reason
        }
        $one=$false
        for ($i=0;$i -lt $sites.Count;$i++) {
            if ($app.HasExited) { break }
            $first=Invoke-204 $Curl $sites[$i] $locals[$i]
            if ($first -lt 0) { continue }
            $one=$true
            $second=Invoke-204 $Curl $sites[$i] $locals[$i]
            if ($second -ge 0 -and !$app.HasExited) { return New-Result $port '真实连接通过（连续两次 HTTPS 204）' $second }
        }
        if ($one) { return New-Result $port '连接不稳定，不推荐' }
        return New-Result $port 'HTTPS 未通过，不能据此断定 UDP 被阻断'
    } finally {
        foreach ($item in $reserved) { $item.Stop() }
        if ($null -ne $pipe) { $pipe.Dispose() }
        try { Stop-PrivateProcess $app } finally { Stop-DirectRelay $relay }
    }
}

function Select-Recommendation([array]$Results,[int]$DefaultPort) {
    # Keep a working default; break ties by the server's configuration order, not one noisy timing sample.
    $ok=@($Results | Where-Object Ok)
    if (!$ok.Count) { return 0 }
    if ($ok.Port -contains $DefaultPort) { return $DefaultPort }
    return $ok[0].Port
}

function Test-Route($Offers,[Net.IPAddress]$Address,[string]$Client,[string]$Curl,$Adapter) {
    $results=@()
    foreach ($offer in $Offers.Items) {
        Write-Host "正在验证 UDP $($offer.Port) …"
        $r=Test-HyEndpoint $offer $Address $Client $Curl $Adapter
        $results+=$r
        $time=if ($r.Ok) { "，第二次请求 $($r.Millis) ms" } else { '' }
        Write-Host "UDP $($r.Port)：$($r.Reason)$time"
    }
    return Select-Recommendation $results $Offers.Items[0].Port
}

function Set-RecommendedPort([string]$Ssh,[string]$AliasName,[string]$Id,[int]$Port,[string]$State,[string]$Consent) {
    Assert-Input $AliasName $Id
    if ($Consent -cne '1' -or $State -cnotmatch '^[a-f0-9]{64}\z' -or $Port -lt 1 -or $Port -gt 65535) { throw 'consent' }
    $null=Invoke-Manager $Ssh $AliasName "sync-port $Id $Port --if-state $State" $Consent
    Write-Host "已校正默认导出端口为 $Port。旧监听保留，已导入的客户端不会自动更新。"
}

function Start-HyCheck {
    if (!$IsWindows -or [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') { throw 'system' }
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) { throw 'console' }
    [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
    $aliasName=$Server
    if (!$aliasName) { $aliasName=Read-Host '请输入你已用密钥成功登录过的 SSH 别名（不要输入密码）' }
    Assert-Input $aliasName $Node
    $ssh=Get-NativeTool 'ssh.exe' '\System32\OpenSSH\ssh.exe'
    $curl=Get-NativeTool 'curl.exe' '\System32\curl.exe'
    $target=Get-SshTarget $ssh $aliasName
    Write-Host "服务器：$target ｜ 节点：$Node ｜ 只测试已配置的固定公网端口"
    Write-Host '将用 SSH 在内存读取敏感链接，运行官方 HY2 并访问 Google / Cloudflare 测试页。首次可能下载约 25 MB。'
    $consent=Read-Host '1 开始检测，其他键取消。不会自动修改服务器或剪贴板'
    if ($consent -cne '1') { return }
    $client=Get-Client $curl
    $offers=Get-Offers $ssh $aliasName $Node $consent
    $default=$offers.Items[0]
    $addresses=@([Net.Dns]::GetHostAddresses($default.Domain) | Where-Object AddressFamily -eq InterNetwork | Select-Object -Unique)
    if ($addresses.Count -ne 1) { throw 'dns' }
    $mode=if ($default.Key) { 'Salamander 混淆' } else { '未混淆' }
    Write-Host "默认 UDP $($default.Port) ｜ $mode ｜ 严格 TLS ｜ 系统线路"
    $selected=Test-Route $offers $addresses[0] $client $curl $null
    $direct=$false
    if (!$selected) {
        $adapter=Get-DirectAdapter $addresses[0] $default.Port
        if ($adapter) {
            Write-Host '系统线路未通过。可另用实体网卡直连复测，可能绕开本机 VPN，服务器将看到直连来源；不修改系统路由。'
            if ((Read-Host '1 同意直连复测，其他键跳过') -ceq '1') {
                $direct=$true
                $selected=Test-Route $offers $addresses[0] $client $curl $adapter
            }
        }
    }
    if (!$selected) {
        Write-Host '没有验证通过的端口，不推荐、不修改。请核对客户端路由、混淆设置、服务和公网 UDP 放行。'
        if ($offers.Items.Count -eq 1) { Write-Host '只登记了一个固定公网端口，无法自动选出备用端口。工具不会自行开放新端口。' }
        return
    }
    if ($direct) { Write-Host '仅实体网卡直连通过。若 v2rayN 仍失败，请核对 TUN 和节点地址的直连路由。' }
    Write-Host "推荐 UDP $selected。旧节点不用删除；变更混淆后请用新链接。"
    if ($selected -ne $default.Port -and !$offers.State) { Write-Host '当前是 0.5.1。可复制推荐链接；要校正默认端口，选 VPS 首页 4 → 11 → 6，或将管理器升级至 0.5.2 后在这里确认。' }
    Write-Host '链接含密码。请关闭剪贴板历史和云同步，粘贴后清空剪贴板。'
    if ((Read-Host '1 复制推荐链接，其他键跳过') -ceq '1') {
        $chosen=@($offers.Items | Where-Object Port -eq $selected)
        if ($chosen.Count -ne 1) { throw 'format' }
        Microsoft.PowerShell.Management\Set-Clipboard -Value $chosen[0].Link
        Write-Host '已复制，请在 v2rayN 主窗口按 Ctrl+V 导入并实测。'
    }
    if ($selected -ne $default.Port -and $offers.State) {
        Write-Host "可将 $Node 默认导出改为 UDP $selected。有恢复快照，保留旧监听，不重启节点。仅在自己的客户端确认可用后选择。"
        $choice=Read-Host '1 确认校正默认端口，其他键保持原样'
        if ($choice -ceq '1') { Set-RecommendedPort $ssh $aliasName $Node $selected $offers.State $choice }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    try { Start-HyCheck } catch {
        $messages=@{
            'tools'='需要 Windows 自带的 OpenSSH 客户端和 curl。'; 'input'='SSH 别名或节点编号无效。'
            'console'='请在自己的交互终端运行。'; 'system'='目前支持 Windows x64。'
            'digest'='HY2 客户端校验失败，未运行。'; 'download'='未能下载官方客户端，请按说明手动下载。'
            'ssh-target'='请使用已核验的 root SSH 直连别名。'; 'ssh'='SSH 失败。请先用 Windows OpenSSH 核对主机密钥和密钥登录。'
            'version'='请先升级管理器至 0.5.2。'; 'format'='导出格式不一致，未继续。'; 'legacy'='旧版仅兼容普通公网固定端口直连节点，请升级管理器。'
            'hopping'='跳跃模式请用原生客户端实测。'; 'export'='无法导出节点，请核对安装、配置和恢复记录。'
            'dns'='要求节点域名解析出唯一 IPv4 地址，请检查本机 DNS。'; 'adapter'='无法绑定直连网卡，未修改系统路由。'
            'stale'='节点已变化，请重新测试。'; 'sync'='未能确认校正结果，请在服务器输入 hy status 核对。'
        }
        $why=$_.Exception.Message
        if ($messages.ContainsKey($why)) { Write-Host $messages[$why] }
        else { Write-Host '检测中止，请核对客户端、网络和服务器状态。为保护凭据，未打印原始错误。' }
        exit 1
    }
}
