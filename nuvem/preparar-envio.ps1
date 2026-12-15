# Prepara o que vai para o servidor na nuvem: o programa e uma cópia do banco.
# Rode no PC, na pasta do projeto:  powershell -ExecutionPolicy Bypass -File nuvem\preparar-envio.ps1
# Os dois arquivos ficam em cerebro-backups\ (fora do Git). O backup tem seus dados pessoais:
# apague depois de restaurar no servidor.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$docker = (Get-Command docker -ErrorAction SilentlyContinue).Source
if (-not $docker) { $docker = "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe" }
New-Item -ItemType Directory -Force cerebro-backups | Out-Null

Write-Host "== copiando o banco"
& $docker exec tanya-banco pg_dump -U tanya -d tanya --format=custom --file=/tmp/tanya.dump
if ($LASTEXITCODE -ne 0) { throw "pg_dump falhou (o Docker e o banco estão ligados?)" }
& $docker cp tanya-banco:/tmp/tanya.dump cerebro-backups\tanya.dump
& $docker exec tanya-banco rm -f /tmp/tanya.dump

Write-Host "== empacotando o programa"
tar -czf cerebro-backups\tanya-programa.tgz `
  --exclude=.git --exclude=.venv --exclude=__pycache__ --exclude=.pytest_cache `
  --exclude=Cerebro-Tanya --exclude=cerebro-backups --exclude=dora --exclude=.env `
  --exclude=memoria.json --exclude=.cerebro-token --exclude=.voz-uso.json .
if ($LASTEXITCODE -ne 0) { throw "tar falhou" }

Get-ChildItem cerebro-backups\tanya.dump, cerebro-backups\tanya-programa.tgz | Select-Object Name, Length
Write-Host "Pronto. Agora envie os dois arquivos para o servidor (veja nuvem\LEIAME.md)."
