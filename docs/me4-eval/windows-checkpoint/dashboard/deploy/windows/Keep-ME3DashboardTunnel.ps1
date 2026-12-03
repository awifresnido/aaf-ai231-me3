# Keep the dashboard available on localhost after the Pi or SSH session restarts.
$ErrorActionPreference = 'Stop'
$ssh = Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
$port = 9010

while ($true) {
    $listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    if ($port -notin $listeners.Port) {
        & $ssh -N -o BatchMode=yes -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -o ConnectTimeout=8 -o ServerAliveInterval=10 -o ServerAliveCountMax=2 -L "${port}:127.0.0.1:${port}" aldwinrpi4@192.168.5.12
    }
    Start-Sleep -Seconds 4
}
