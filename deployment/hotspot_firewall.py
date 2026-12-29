"""Synchronize only the two existing Private RAG TCP 8443 rules."""
import base64
from ipaddress import IPv4Address
import subprocess

from deployment.device_access import is_hotspot, validate


def addresses(ips):
    allowed = []
    for ip in ips:
        if not is_hotspot(validate(ip)):
            raise ValueError("Only hotspot clients belong in the hotspot firewall.")
        allowed.append(IPv4Address(ip))
    allowed.sort()
    start = IPv4Address("1.0.0.0")
    blocked = []
    for addr in allowed:
        if addr > start:
            blocked.append(str(start) if addr == start+1 else f"{start}-{addr-1}")
        start = addr+1
    blocked.extend([f"{start}-223.255.255.255", "::/1", "8000::/1"])
    return [str(ip) for ip in allowed], blocked


def sync(ips):
    allowed, blocked = addresses(ips)
    # Only canonical IP literals enter the elevated command. No filenames or labels.
    allow = ",".join(allowed)
    deny = ",".join(blocked)
    script = r"""
    $ErrorActionPreference='Stop'
    $program=Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'
    $rule='PrivateRAGStudents8443'
    $guard='PrivateRAG8443Guard'
    $ips='ALLOW_IPS'
    $ranges='BLOCK_IPS'.Split(',')
    $blockRule=Get-NetFirewallRule -Name $guard
    $port=$blockRule|Get-NetFirewallPortFilter
    if ($blockRule.Action -ne 'Block' -or $blockRule.Direction -ne 'Inbound' -or
        $port.LocalPort -ne '8443' -or $port.Protocol -ne 'TCP' -or
        ($blockRule|Get-NetFirewallApplicationFilter).Program -ne $program) {exit 2}
    $existing=Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue
    if ($ips) {
        $argsMap=@{Name=$rule;Direction='Inbound';Action='Allow';Program=$program;
            Protocol='TCP';LocalPort=8443;LocalAddress='10.162.44.65';InterfaceAlias='Wi-Fi';
            RemoteAddress=$ips.Split(',');Profile=@('Public','Private');Enabled='True'}
        if ($existing) {Set-NetFirewallRule @argsMap}
        else {New-NetFirewallRule @argsMap -DisplayName 'Private RAG hotspot dashboard'}
    } elseif ($existing) {Disable-NetFirewallRule -Name $rule}
    Set-NetFirewallRule -Name $guard -RemoteAddress $ranges
    """.replace("ALLOW_IPS", allow).replace("BLOCK_IPS", deny)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    command = ("$ErrorActionPreference='Stop'; $p=Start-Process powershell.exe -Verb RunAs "
               "-WindowStyle Hidden -Wait -PassThru -ArgumentList '-NoProfile -EncodedCommand "
               + encoded + "'; exit $p.ExitCode")
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True)
