@echo off
rem Liga o banco e o cerebro da Tanya em segundo plano. Usado na inicializacao do Windows.
rem Senhas e chaves NAO ficam aqui: TANYA_BANCO_URL, GEMINI_API_KEY e OPENROUTER_API_KEY
rem precisam estar salvas nas variaveis do seu usuario do Windows.
rem Registro do que acontece: %LOCALAPPDATA%\tanya-cerebro.log
cd /d "%~dp0"
set "DOCKER=%ProgramFiles%\Docker\Docker\resources\bin\docker.exe"
set "LOG=%LOCALAPPDATA%\tanya-cerebro.log"
echo ==== %date% %time% iniciando >> "%LOG%"

rem espera o Docker Desktop ficar pronto (ate uns 5 minutos)
for /l %%i in (1,1,60) do (
  "%DOCKER%" info >nul 2>&1 && goto docker_pronto
  timeout /t 5 /nobreak >nul
)
echo Docker nao ficou pronto. >> "%LOG%"
exit /b 1

:docker_pronto
"%DOCKER%" start tanya-banco >> "%LOG%" 2>&1
timeout /t 5 /nobreak >nul
if "%TANYA_PROVEDOR%"=="" set "TANYA_PROVEDOR=cadeia"

rem se cair, liga de novo depois de 10 segundos
:servidor
.venv\Scripts\python.exe -m cerebro servir >> "%LOG%" 2>&1
echo ==== %date% %time% o servidor parou, religando >> "%LOG%"
timeout /t 10 /nobreak >nul
goto servidor
