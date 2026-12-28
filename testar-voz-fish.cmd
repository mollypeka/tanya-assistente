@echo off
rem Testa a voz da Fish Audio. A chave e digitada por voce e nao fica gravada em lugar nenhum.
setlocal
cd /d "%~dp0"
set "FISH_VOICE_ID=f8c62d0d4fae46f8b44ab141e990a7e2"
set "FISH_API_KEY="
echo.
echo   Clique aqui nesta janela, cole a chave (botao direito do mouse) e aperte Enter.
echo.
set /p "FISH_API_KEY=Chave: "
.venv\Scripts\python.exe assistente.py --testar-voz
endlocal
