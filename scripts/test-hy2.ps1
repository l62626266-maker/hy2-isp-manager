#Requires -Version 7.4
<#
.SYNOPSIS
检查自己管理的 HY2 节点：单个端口的 QUIC / HTTP3 握手和系统证书验证。
不发送节点密码，不验证 HY2 登录或出口。仅适用于标准、未启用混淆的 QUIC。
.EXAMPLE
./test-hy2.ps1 -ServerName node.example.com -Port 8443
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidateNotNullOrEmpty()] [string] $ServerName,
    [Parameter(Mandatory)] [ValidateRange(1,65535)] [int] $Port,
    [System.Net.IPAddress] $Address,
    [System.Net.IPAddress] $LocalAddress,
    [ValidateRange(2,30)] [int] $TimeoutSeconds = 8
)
$ErrorActionPreference = 'Stop'
if ([Uri]::CheckHostName($ServerName) -ne [UriHostNameType]::Dns) {
    throw '请填写证书对应的域名，不要填写网址、节点链接或 IP。'
}
if (-not [Net.Quic.QuicConnection]::IsSupported) {
    throw '本机不支持 QUIC，请使用支持 QUIC 的 PowerShell 7.4+ 环境。'
}
if (-not $Address) {
    $addresses = [Net.Dns]::GetHostAddresses($ServerName)
    if ($LocalAddress) {
        $addresses = @($addresses | Where-Object AddressFamily -eq $LocalAddress.AddressFamily)
    }
    $Address = $addresses | Select-Object -First 1
}
if (-not $Address) { throw '没有匹配的 DNS 地址。' }
$options = [Net.Quic.QuicClientConnectionOptions]::new()
$options.RemoteEndPoint = [Net.IPEndPoint]::new($Address, $Port)
if ($LocalAddress) { $options.LocalEndPoint = [Net.IPEndPoint]::new($LocalAddress, 0) }
$options.DefaultStreamErrorCode = 0x100
$options.DefaultCloseErrorCode = 0x100
$tls = [Net.Security.SslClientAuthenticationOptions]::new()
$tls.TargetHost = $ServerName
$tls.EnabledSslProtocols = [Security.Authentication.SslProtocols]::Tls13
$tls.ApplicationProtocols = [Collections.Generic.List[Net.Security.SslApplicationProtocol]]::new()
$tls.ApplicationProtocols.Add([Net.Security.SslApplicationProtocol]::Http3)
$options.ClientAuthenticationOptions = $tls
$limit = [Threading.CancellationTokenSource]::new([TimeSpan]::FromSeconds($TimeoutSeconds))
$conn = $null
try {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $conn = [Net.Quic.QuicConnection]::ConnectAsync($options, $limit.Token).AsTask().GetAwaiter().GetResult()
    $clock.Stop()
    [pscustomobject]@{
        Server = $ServerName; UDP = $Port; TLS = '1.3'; ALPN = $conn.NegotiatedApplicationProtocol.ToString()
        Certificate = 'Verified'; HandshakeMs = $clock.ElapsedMilliseconds; HY2Login = 'Not tested'
    }
} catch {
    throw ('QUIC/TLS 未通过，检查地址、端口、证书、混淆和本机路由：' + $_.Exception.GetBaseException().Message)
} finally {
    $limit.Dispose()
    if ($null -ne $conn) { $conn.DisposeAsync().AsTask().GetAwaiter().GetResult() | Out-Null }
}
