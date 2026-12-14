#Requires -Version 7.4
# Offline only. No SSH, real nodes, network, downloads or clipboard interaction.
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot '../scripts/hy-check.ps1')
$script:passed=0
function Check([bool]$Condition,[string]$Name) {
    if (!$Condition) { throw "Test failed: $Name" }
    $script:passed++
}
function Reject([scriptblock]$Action,[string]$Expected) {
    $rejected=$false
    try { $null=& $Action } catch { $rejected=$_.Exception.Message -ceq $Expected }
    Check $rejected "reject $Expected"
}
$token='a'*48
$state='b'*64
$u="hysteria2://${token}@example.invalid:443/?sni=example.invalid&insecure=0#example"
$v=$u.Replace('#example','&obfs=salamander&obfs-password=Example_key.42%21#example')
$alt=$v.Replace(':443/',':8443/')
$packet="1`nHY2CHECK/1 $state 2`n$v`n$alt`n"
$offers=Read-Offers $packet
Check ($offers.Items.Count -eq 2 -and $offers.Items[0].Port -eq 443 -and $offers.Items[1].Port -eq 8443) 'ordered fixed ports'
Check ($offers.Items[1].Key -ceq 'Example_key.42!' -and $offers.Items[1].Auth -ceq $token) 'decode obfs and preserve auth'
Check ((Read-Offer $u).Key -ceq '') 'plain mode'
Check ((Read-Offers "HY2CHECK/1 $state 1`n$u`n").Items.Count -eq 1) 'single port'
foreach ($bad in @($v.Replace('insecure=0','insecure=1'), $u.Replace('sni=example','sni=other'),
                    $u.Replace(':443/',':0/'),$u.Replace(':443/',':65536/'),$u.Replace('#example','&mport=2-3#example'),
                    $u.Replace('example.invalid','127.0.0.1'),$v.Replace('%21','%0A'),$v.Replace('salamander','unknown'))) {
    Reject { Read-Offer $bad } 'format'
}
foreach ($bad in @($packet.Replace(' 2', ' 3'),$packet.Replace(' 2',' 9'),$packet.Replace($alt,$v),
                    $packet.Replace($alt,$alt.Replace('example.invalid','other.invalid')),
                    $packet.Replace($alt,$alt.Replace('key.42','key.44')), ($packet+$packet),
                    $packet.Replace($alt,$alt.Replace($token,('f'*48))))) {
    Reject { Read-Offers $bad } 'format'
}
$old=@'
网络类型: 普通公网 VPS
HY2-Direct                   active=active   enabled=enabled  内部/公网 UDP=443/443
  配置：混淆 开启（Salamander） ｜ 端口跳跃 关闭
  服务端 UDP=443,8443；默认导出=443。临时换端口选 5 → 8，校正记录选 4 → 11 → 6。
'@ + "`n"
$compat=Read-LegacyOffers $old "$v`n"
Check (!$compat.State -and $compat.Items.Count -eq 2 -and $compat.Items[1].Link -ceq $alt) 'legacy link without default change'
Reject { Read-LegacyOffers ($old.Replace('普通公网 VPS','NAT')) $v } 'legacy'
Reject { Read-LegacyOffers ($old.Replace('跳跃 关闭','跳跃 开启')) $v } 'legacy'
Reject { Read-LegacyOffers ($old.Replace('443,8443','443,443')) $v } 'legacy'
Reject { Read-LegacyOffers $old $alt } 'legacy'
$ok=New-Result 443 'ok' 120
$other=New-Result 8443 'ok' 100
$bad=New-Result 443 'no'
Check ((Select-Recommendation @($ok,$other) 443) -eq 443) 'keep working default'
Check ((Select-Recommendation @($bad,$other) 443) -eq 8443) 'recommend only verified alternative'
Check ((Select-Recommendation @($bad) 443) -eq 0) 'no success, no recommendation'
Check ((Select-Recommendation @() 443) -eq 0) 'no evidence, no recommendation'
Reject { Assert-Input '-not-a-host' 'direct' } 'input'
Reject { Assert-Input 'demo' 'direct; echo' } 'input'
Reject { Get-Offers 'x' 'demo' 'direct' '' } 'consent'
Reject { Set-RecommendedPort 'x' 'demo' 'direct' 8443 $state '0' } 'consent'
Reject { Set-RecommendedPort 'x' 'demo' 'direct' 8443 '' '1' } 'consent'
function Invoke-Manager([string]$Ssh,[string]$AliasName,[string]$Command,[string]$Confirmation='') {
    if ($Ssh -ne 'mock' -or $AliasName -ne 'demo') {throw 'unexpected command'}
    if ($Command -eq 'version') { return '0.5.2' }
    if ($Confirmation -ne '1') {throw 'no consent'}
    if ($Command -eq 'export direct --candidates') {return $packet}
    if ($Command -ceq "sync-port direct 8443 --if-state $state") { $script:updated=$true;return 'ok' }
    throw 'unexpected command'
}
$script:updated=$false
$simulated=Get-Offers 'mock' 'demo' 'direct' '1'
Check (!$script:updated -and $simulated.Items.Count -eq 2) 'query cannot write'
Set-RecommendedPort 'mock' 'demo' 'direct' 8443 $simulated.State '1' 6>$null
Check $script:updated 'only confirm guarded sync'
Write-Host "PASS: $script:passed client checks"
