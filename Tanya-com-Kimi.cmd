@echo off
rem Tanya pensando com o Kimi (pesos abertos) no servidor de testes da NVIDIA.
rem O que voce escrever aqui SAI do seu PC. Suas notas pessoais nao vao junto.
rem A chave e criada em build.nvidia.com, pedida so na primeira vez e nunca fica neste arquivo.
cd /d "%~dp0"
if defined NVIDIA_API_KEY goto abrir
echo.
echo  Crie a chave gratis em build.nvidia.com, cole aqui (botao direito) e aperte Enter.
set /p "NVIDIA_API_KEY=Chave NVIDIA: "
if not defined NVIDIA_API_KEY goto fim
setx NVIDIA_API_KEY "%NVIDIA_API_KEY%" >nul
:abrir
set "TANYA_KIMI=1"
call Falar-com-a-Tanya.cmd texto --texto
:fim
