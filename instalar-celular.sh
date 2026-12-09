#!/data/data/com.termux/files/usr/bin/bash
# Instala a Tanya no Termux (Android). Rode no Termux:  bash instalar-celular.sh
set -e

echo ">> Atualizando o Termux..."
pkg update -y && pkg upgrade -y

echo ">> Instalando Python, ponte com o Android e compiladores..."
pkg install -y python termux-api rust binutils clang

echo ">> Instalando o cérebro (pode levar 10-20 min na primeira vez)..."
export ANDROID_API_LEVEL=$(getprop ro.build.version.sdk)
pip install anthropic

echo ">> Opcional: voz Francisca (mais bonita que a do Android)..."
pkg install -y mpv || true
AIOHTTP_NO_EXTENSIONS=1 pip install edge-tts || echo "   (sem voz Francisca, vou usar a voz do Android)"

mkdir -p ~/tanya
cp -f "$(dirname "$0")/assistente.py" "$(dirname "$0")/personalidade.txt" ~/tanya/ 2>/dev/null || true

cat > "$PREFIX/bin/tanya" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
cd ~/tanya && python assistente.py "$@"
EOF
chmod +x "$PREFIX/bin/tanya"

echo
echo "Pronto! Agora configure as chaves (veja o guia) e digite:  tanya"
