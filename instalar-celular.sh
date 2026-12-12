#!/data/data/com.termux/files/usr/bin/bash
# Instala a Tanya no Termux (Android). Rode no Termux:  bash instalar-celular.sh
set -e

echo ">> Atualizando o Termux..."
pkg update -y
yes | apt-get -y -o Dpkg::Options::="--force-confnew" upgrade || true

echo ">> Instalando Python, ponte com o Android e tocador de som..."
pkg install -y python termux-api mpv

echo ">> Instalando a conexão com o cérebro (Gemini grátis)..."
pip install httpx

echo ">> Voz Francisca (grátis)..."
AIOHTTP_NO_EXTENSIONS=1 pip install edge-tts || echo "   (sem voz Francisca, vou usar a voz do Android)"

mkdir -p ~/tanya
cp -f "$(dirname "$0")/assistente.py" "$(dirname "$0")/voz.py" "$(dirname "$0")/personalidade.txt" ~/tanya/ 2>/dev/null || true

cat > "$PREFIX/bin/tanya" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
cd ~/tanya && python assistente.py "$@"
EOF
chmod +x "$PREFIX/bin/tanya"

echo
echo "Pronto! Agora configure a chave grátis do Gemini (veja o CELULAR.md) e digite:  tanya"
