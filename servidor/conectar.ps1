# Liga a Tanya no CÉREBRO GRANDE que está rodando num servidor alugado.
# Abre um túnel SSH seguro (o Ollama do servidor fica só no localhost dele) e sobe a Tanya apontada para lá.
#
#   powershell -ExecutionPolicy Bypass -File servidor\conectar.ps1 usuario@IP-do-servidor
#   powershell -ExecutionPolicy Bypass -File servidor\conectar.ps1 usuario@IP -Modelo tanya -Contexto 32768
#
# Quando você fechar a Tanya, o túnel fecha junto. Nada do servidor fica exposto na internet.
param(
    [Parameter(Mandatory = $true)] [string] $Servidor,   # ex.: root@203.0.113.9  ou  usuario@meuservidor
    [string] $Modelo = "tanya",
    [int] $Contexto = 32768,
    [int] $Porta = 11434
)

$ErrorActionPreference = "Stop"
$Projeto = Split-Path $PSScriptRoot -Parent

Write-Host "Abrindo o túnel seguro para $Servidor (porta $Porta)..." -ForegroundColor Cyan
$tunel = Start-Process ssh -PassThru -ArgumentList @(
    "-N", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=30",
    "-L", "$Porta`:localhost:$Porta", $Servidor
)
try {
    # espera o cérebro grande responder pelo túnel
    $ok = $false
    foreach ($i in 1..30) {
        Start-Sleep 1
        try { Invoke-RestMethod "http://127.0.0.1:$Porta/api/tags" -TimeoutSec 3 | Out-Null; $ok = $true; break } catch {}
    }
    if (-not $ok) { throw "O cérebro grande não respondeu pelo túnel. O servidor está ligado e o 'provisao-servidor.sh' rodou lá?" }

    Write-Host "Conectada ao cérebro grande. Subindo a Tanya (modelo '$Modelo')..." -ForegroundColor Green
    $env:TANYA_LOCAL_URL = "http://127.0.0.1:$Porta"   # pelo túnel = localhost, passa na trava de segurança dela
    $env:TANYA_MODELO = $Modelo
    $env:TANYA_CONTEXTO = "$Contexto"
    Push-Location $Projeto
    try { & (Join-Path $Projeto ".venv\Scripts\python.exe") (Join-Path $Projeto "assistente.py") }
    finally { Pop-Location }
}
finally {
    if ($tunel -and -not $tunel.HasExited) { Stop-Process -Id $tunel.Id -ErrorAction SilentlyContinue }
    Write-Host "Túnel fechado." -ForegroundColor Cyan
}
