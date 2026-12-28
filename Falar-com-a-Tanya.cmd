@echo off
rem Abre a Tanya com o cerebro proprio (Ollama, neste PC). Nenhuma IA de fora responde por ela.
rem Ouvido: Whisper neste PC. Voz: Fish Audio (so le o texto dela); sem internet, a Dora assume.
rem A chave da voz e pedida so na primeira vez e fica nas variaveis do seu usuario do Windows,
rem nunca neste arquivo. Para trocar: Falar-com-a-Tanya.cmd trocar
rem Para usar so a voz Dora (tudo offline): Falar-com-a-Tanya.cmd dora
cd /d "%~dp0"
if /i "%~1"=="trocar" set "FISH_API_KEY="
set "TANYA_NUVEM="
set "TANYA_VOZ_FISH=1"
if /i "%~1"=="dora" set "TANYA_VOZ_FISH="
rem Voz dela na Fish Audio (Guerreira Mistica Brasileira). Para mudar, troque o codigo abaixo.
set "FISH_VOICE_ID=b2a8078022174971a630fcd6296f57b9"
setx FISH_VOICE_ID "%FISH_VOICE_ID%" >nul

if not defined TANYA_VOZ_FISH goto cerebro
if defined FISH_API_KEY goto cerebro
echo.
echo  VOZ: cole a chave da Fish Audio (botao direito do mouse) e aperte Enter.
set /p "FISH_API_KEY=Chave da voz: "
if defined FISH_API_KEY setx FISH_API_KEY "%FISH_API_KEY%" >nul

:cerebro
rem Liga o Ollama (o motor do cerebro dela) se ele ainda nao estiver rodando
powershell -NoProfile -Command "try { Invoke-WebRequest http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 2 | Out-Null } catch { exit 1 }"
if errorlevel 1 (
  echo  Ligando o cerebro da Tanya...
  start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
  timeout /t 5 /nobreak >nul
)

rem Atualiza o codigo da Tanya (se houver versao nova no GitHub); sem internet, segue com o atual
git pull --ff-only -q >nul 2>&1

echo.
.venv\Scripts\python.exe assistente.py %2 %3
pause
