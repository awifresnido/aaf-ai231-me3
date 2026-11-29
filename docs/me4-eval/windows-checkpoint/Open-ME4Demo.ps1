$ErrorActionPreference = 'Stop'
$address = 'http://127.0.0.1:18114'
try {
    $null = Invoke-RestMethod "$address/health" -TimeoutSec 3
} catch {
    wsl.exe --exec tmux new-session -d -s me4-demo-browser ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=20 -L 127.0.0.1:18114:127.0.0.1:8014 aldwinrpi4@192.168.5.12
    Start-Sleep -Seconds 2
    $null = Invoke-RestMethod "$address/health" -TimeoutSec 5
}
Start-Process $address
