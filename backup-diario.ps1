# Backup diário da Tanya. Roda sozinho todo dia (Agendador de Tarefas do Windows).
#
#  1. Código  -> GitHub tanya-assistente (público; o .gitignore deixa de fora segredos e a mente)
#  2. Mente   -> GitHub tanya-mente (privado)
#  3. Google Drive (pelo app Google Drive para computador), pasta Tanya-Backup. ENXUTO por padrão,
#     porque o Drive grátis é só 15 GB. Guarda o que é insubstituível e pequeno:
#       projeto/          a pasta inteira do projeto, treino incluso (sem o .venv, lixo do Python e segredos)
#       docker/           a lista das imagens do Docker (para repuxar quando precisar)
#       antigos/DATA.zip  o que mudou ou foi apagado em cada dia, compactado (dá para voltar no tempo)
#     O que é GRANDE e refazível fica de fora (não precisa de backup, dá para refazer):
#       cérebro Ollama -> baixa/recria o modelo;  ouvido Whisper -> baixa de novo;
#       arsenal Kali   -> remonta com pentest/provisao-kali.sh.
#     Para incluir esses também (cerebro-ollama/, ouvido-whisper/, wsl-kali/), rode com TANYA_BACKUP_PESADO=1.
#
# Rodar na mão:   powershell -ExecutionPolicy Bypass -File backup-diario.ps1
#   com pesado:   $env:TANYA_BACKUP_PESADO="1"; powershell -ExecutionPolicy Bypass -File backup-diario.ps1
# Restaurar:      arsenal -> wsl --import kali-linux <pasta> wsl-kali\kali-linux-arsenal.tar.gz (se tiver o pesado)
# Outro destino:  variável TANYA_BACKUP_DESTINO (ex.: D:\Tanya-Backup)

$ErrorActionPreference = "Continue"
$Projeto = $PSScriptRoot
$Pasta = Join-Path $env:USERPROFILE ".tanya-backup"
New-Item -ItemType Directory -Force $Pasta | Out-Null
$Log = Join-Path $Pasta "backup.log"
$Hoje = Get-Date -Format "yyyy-MM-dd"
# Por padrão o backup é ENXUTO: só o que é insubstituível e pequeno (projeto, mente, treino).
# O que é grande E refazível (cérebro do Ollama, ouvido Whisper, arsenal Kali) só entra com TANYA_BACKUP_PESADO=1.
$Pesado = ($env:TANYA_BACKUP_PESADO -eq "1")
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
if ($Pesado) {
    $Modelos = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }
    Copiar $Modelos "cerebro-ollama" @()
    $Whisper = Join-Path $env:USERPROFILE ".cache\huggingface\hub"
    Get-ChildItem $Whisper -Directory -Filter "models--*whisper*" -ErrorAction SilentlyContinue | ForEach-Object {
        Copiar $_.FullName ("ouvido-whisper\" + $_.Name) @()
    }
} else {
    Anotar "Cérebro e ouvido: pulados (grandes e refazíveis). Para incluir, rode com TANYA_BACKUP_PESADO=1"
}

# Leva o cérebro dela (memória, personalidade, aulas) para a Tanya Pro, se a pasta existir no Drive
$TanyaPro = Join-Path (Split-Path $Destino) "Tanya-Pro"
$PyProjeto = Join-Path $Projeto ".venv\Scripts\python.exe"
if ((Test-Path $TanyaPro) -and (Test-Path $PyProjeto)) {
    $env:PYTHONIOENCODING = "utf-8"
    & $PyProjeto (Join-Path $Projeto "cerebro_pro.py") $TanyaPro *>&1 | Add-Content $Log -Encoding utf8
    Anotar ("Tanya Pro, cérebro: " + $(if ($LASTEXITCODE -eq 0) { "ok" } else { "erro $LASTEXITCODE" }))
}

# 3b. O que é pesado de baixar, compactado (para não precisar baixar de novo):
#     o arsenal do terminal (Kali no WSL). Exporta no máximo uma vez por semana.
function Tem-Distro($nome) {
    $saida = ((wsl -l -q 2>$null) -join "`n") -replace "`0", ""
    return ($saida -split "`r?`n" | ForEach-Object { $_.Trim() }) -contains $nome
}

$Kali = if ($env:TANYA_KALI) { $env:TANYA_KALI } else { "kali-linux" }
$AlvoKali = Join-Path $Destino "wsl-kali"
$TarGz = Join-Path $AlvoKali "$Kali-arsenal.tar.gz"
$recente = (Test-Path $TarGz) -and (((Get-Date) - (Get-Item $TarGz).LastWriteTime).TotalDays -lt 7)
if ($Pesado -and (Get-Command wsl -ErrorAction SilentlyContinue) -and (Tem-Distro $Kali) -and -not $recente) {
    New-Item -ItemType Directory -Force $AlvoKali | Out-Null
    $tmpTar = Join-Path $Pasta "$Kali.tar"
    Anotar "Kali: exportando o arsenal do terminal (pode demorar alguns minutos)..."
    wsl --export $Kali "$tmpTar" 2>&1 | Out-Null
    if ((Test-Path $tmpTar) -and (Get-Item $tmpTar).Length -gt 0) {
        try {
            $ent = [IO.File]::OpenRead($tmpTar)
            $sai = [IO.File]::Create($TarGz)
            $gz = New-Object IO.Compression.GzipStream($sai, [IO.Compression.CompressionLevel]::Optimal)
            $ent.CopyTo($gz); $gz.Dispose(); $sai.Dispose(); $ent.Dispose()
            Anotar ("Kali no Drive: ok (" + [math]::Round((Get-Item $TarGz).Length / 1GB, 2) + " GB compactado)")
        } catch { Anotar "Kali: falhou ao compactar: $_" }
        Remove-Item $tmpTar -Force -ErrorAction SilentlyContinue
    } else { Anotar "Kali: a exportação não gerou arquivo (o WSL estava em uso?)" }
} elseif (-not $Pesado) { Anotar "Kali: pulado (refazível com o pentest/provisao-kali.sh). Para incluir, TANYA_BACKUP_PESADO=1" }
elseif ($recente) { Anotar "Kali no Drive: já está atual (menos de 7 dias), pulei" }

# Docker: a lista das imagens (os blobs são grandes e dá para baixar de novo; guardo o que você tem)
if (Get-Command docker -ErrorAction SilentlyContinue) {
    $dockerDir = Join-Path $Destino "docker"
    New-Item -ItemType Directory -Force $dockerDir | Out-Null
    $imgs = docker image ls --format "{{.Repository}}:{{.Tag}}  {{.Size}}" 2>$null
    if ($imgs) {
        $imgs | Set-Content -Path (Join-Path $dockerDir "imagens.txt") -Encoding utf8
        Anotar "Docker: lista de imagens guardada (para repuxar quando precisar)"
    }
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
