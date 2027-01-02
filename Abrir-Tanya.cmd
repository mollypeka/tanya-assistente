@echo off
rem Abre a janela da Tanya, no motor proprio (sem Ollama). Feche a tela preta para desligar.
rem "Abrir-Tanya.cmd dora" usa so a voz Dora (tudo offline).
cd /d "%~dp0"
set "TANYA_NUVEM="
set "TANYA_MOTOR=proprio"
set "TANYA_VOZ_FISH=1"
if /i "%~1"=="dora" set "TANYA_VOZ_FISH="
set "FISH_VOICE_ID=f8c62d0d4fae46f8b44ab141e990a7e2"
.venv\Scripts\python.exe interface\app.py
if errorlevel 1 pause
