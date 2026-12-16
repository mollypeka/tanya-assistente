# Backup diário da Tanya. Roda sozinho todo dia (Agendador de Tarefas do Windows).
#
#  1. Código  -> GitHub tanya-assistente (público; o .gitignore deixa de fora segredos e a mente)
#  2. Mente   -> GitHub tanya-mente (privado)
#  3. Tudo    -> Google Drive (pelo app Google Drive para computador), pasta Tanya-Backup:
#       projeto/          a pasta inteira do projeto (sem o .venv, lixo do Python e segredos)
#       cerebro-ollama/   o cérebro dela (modelos do Ollama: pesos, olhos e receitas)
#       ouvido-whisper/   o ouvido (Whisper)
#       antigos/DATA.zip  o que mudou ou foi apagado em cada dia, compactado (dá para voltar no tempo)
#     Só copia o que mudou desde o último backup.
#
# Rodar na mão:   powershell -ExecutionPolicy Bypass -File backup-diario.ps1
# Restaurar:      copie de volta as pastas do Drive (cerebro-ollama -> %USERPROFILE%\.ollama\models)
# Outro destino:  variável TANYA_BACKUP_DESTINO (ex.: D:\Tanya-Backup)

$ErrorActionPreference = "Continue"
$Projeto = $PSScriptRoot
$Pasta = Join-Path $env:USERPROFILE ".tanya-backup"
New-Item -ItemType Directory -Force $Pasta | Out-Null
$Log = Join-Path $Pasta "backup.log"
$Hoje = Get-Date -Format "yyyy-MM-dd"
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")

function Anotar($texto) {
    $linha = "$(Get-Date -Format 'yyyy-MM-dd HH:mm') $texto"
    Write-Output $linha
    Add-Content -Path $Log -Value $linha -Encoding utf8
}

function Achar-Drive {
    if ($env:TANYA_BACKUP_DESTINO) { return $env:TANYA_BACKUP_DESTINO }
    foreach ($d in Get-PSDrive -PSProvider FileSystem) {
        foreach ($nome in "Meu Drive", "My Drive") {
            $p = Join-Path $d.Root $nome
            if (Test-Path $p) { return (Join-Path $p "Tanya-Backup") }
        }
    }
    return $null
}

Anotar "=== backup diário começou"

# 1. Código para o GitHub (só se mudou alguma coisa)
Push-Location $Projeto
git add -A 2>$null
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -q -m "Backup diário do código ($Hoje)" 2>$null
    Anotar "código: commit novo"
}
git push -q 2>&1 | Out-Null
Anotar ("código no GitHub: " + $(if ($LASTEXITCODE -eq 0) { "ok" } else { "falhou (sem internet?)" }))
Pop-Location

# 2. Mente para o GitHub privado
$Mente = Join-Path $Projeto "Cerebro-Tanya"
if (Test-Path (Join-Path $Mente ".git")) {
    $quem = @("-c", "user.name=Tanya", "-c", "user.email=tanya@mente.local")
    git -C $Mente @quem add -A 2>$null
    git -C $Mente diff --cached --quiet
    if ($LASTEXITCODE -ne 0) { git -C $Mente @quem commit -q -m "PC: backup diário ($Hoje)" 2>$null }
    git -C $Mente @quem pull -q --rebase --autostash origin main 2>&1 | Out-Null
    git -C $Mente push -q origin HEAD 2>&1 | Out-Null
    Anotar ("mente no GitHub: " + $(if ($LASTEXITCODE -eq 0) { "ok" } else { "falhou (sem internet?)" }))
}

# 3. Tudo para o Google Drive
$Destino = Achar-Drive
if (-not $Destino) {
    Anotar "Drive: não achei o Google Drive no computador (abra o app Google Drive e faça login). Pulei."
    exit 1
}
$Antigos = Join-Path $Pasta "antigos-$Hoje"  # o que o backup ia sobrescrever ou apagar hoje

function Copiar($origem, $nome, $extra) {
    if (-not (Test-Path $origem)) { return }
    $alvo = Join-Path $Destino $nome
    New-Item -ItemType Directory -Force $alvo | Out-Null
    # guarda antes uma cópia do que vai mudar (para o histórico de 30 dias)
    $mudam = robocopy $origem $alvo /MIR /L /NJH /NJS /NDL /NC /NS /FP @extra 2>$null |
             ForEach-Object { $_.Trim() } | Where-Object { $_ }
    foreach ($arq in $mudam) {
        $rel = $arq.Substring($origem.Length).TrimStart("\")
        $velho = Join-Path $alvo $rel
        if (Test-Path -LiteralPath $velho -PathType Leaf) {
            $copia = Join-Path (Join-Path $Antigos $nome) $rel
            New-Item -ItemType Directory -Force (Split-Path $copia) | Out-Null
            Copy-Item -LiteralPath $velho $copia -Force
        }
    }
    robocopy $origem $alvo /MIR /R:2 /W:5 /MT:8 /NP /NFL /NDL /LOG+:$Log @extra | Out-Null
    $ok = $LASTEXITCODE -lt 8  # robocopy: 0 a 7 é sucesso
    Anotar ("Drive " + $nome + ": " + $(if ($ok) { "ok" } else { "erro $LASTEXITCODE" }))
}

Copiar $Projeto "projeto" @("/XD", ".venv", "__pycache__", ".pytest_cache", "/XF", ".cerebro-token", ".env", "*.pyc")
$Modelos = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }
Copiar $Modelos "cerebro-ollama" @()
$Whisper = Join-Path $env:USERPROFILE ".cache\huggingface\hub"
Get-ChildItem $Whisper -Directory -Filter "models--*whisper*" -ErrorAction SilentlyContinue | ForEach-Object {
    Copiar $_.FullName ("ouvido-whisper\" + $_.Name) @()
}

# o histórico do dia vai compactado (sem estragar: zip comum) e fica 30 dias
if (Test-Path $Antigos) {
    $zip = Join-Path $Destino "antigos\$Hoje.zip"
    New-Item -ItemType Directory -Force (Split-Path $zip) | Out-Null
    Compress-Archive -Path (Join-Path $Antigos "*") -DestinationPath $zip -Force
    Remove-Item $Antigos -Recurse -Force
    Anotar "histórico de hoje guardado em antigos\$Hoje.zip"
}
Get-ChildItem (Join-Path $Destino "antigos") -Filter "*.zip" -ErrorAction SilentlyContinue |
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | Remove-Item -Force
Anotar "=== backup diário terminou"
exit 0
