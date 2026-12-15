#!/data/data/com.termux/files/usr/bin/bash
# Tanya Viva: personagem na tela + ações no celular. Rode no Termux:  bash instalar-viva.sh
# Não mexe na sua personalidade nem nas suas chaves. Faz backup do assistente.py antigo.
set -e
AQUI="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/tanya

echo ">> Instalando o que ela precisa (som, microfone, ações)..."
pkg install -y python termux-api mpv ffmpeg
pkg install -y termux-am 2>/dev/null || true
echo ">> Ferramentas de rede e nuvem..."
pkg install -y nmap dnsutils traceroute rclone 2>/dev/null || true
pip install httpx termuxgui edge-tts || pip install httpx

[ -f ~/tanya/assistente.py ] && cp -f ~/tanya/assistente.py ~/tanya/assistente-antes-da-viva.py && echo ">> Backup: ~/tanya/assistente-antes-da-viva.py"
cp -f "$AQUI/assistente.py" "$AQUI/microfone.py" "$AQUI/voz.py" "$AQUI/avatar.py" "$AQUI/acoes.py" "$AQUI/sentidos.py" "$AQUI/avatar_web.py" "$AQUI/aprender.py" "$AQUI/pesquisa.py" "$AQUI/nuvem.py" "$AQUI/controle.py" "$AQUI/visao.py" "$AQUI/diagnostico.py" "$AQUI/dispositivo.py" "$AQUI/skills.py" "$AQUI/autoaperfeicoar.py" "$AQUI/atalhos.py" "$AQUI/memoria_tarefa.py" "$AQUI/ponte_chat.py" ~/tanya/
rm -rf ~/tanya/sprites && mkdir -p ~/tanya/sprites
cp -f "$AQUI"/sprites/*.png ~/tanya/sprites/
[ -f ~/tanya/personalidade.txt ] || cp -f "$AQUI/personalidade.txt" ~/tanya/

cat > "$PREFIX/bin/tanya" <<'EOS'
#!/data/data/com.termux/files/usr/bin/bash
cd ~/tanya && python assistente.py "$@"
EOS
chmod +x "$PREFIX/bin/tanya"

echo
echo "Pronto! Falta só dar as permissões (uma vez só) — veja o GUIA-TANYA-VIVA.md:"
echo "  1. Instale o app Termux:GUI pelo F-Droid."
echo "  2. Em Configurações > Apps: Termux:GUI e Termux -> 'Sobrepor a outros apps' = permitir."
echo "  3. Termux:API -> Microfone, Contatos, Telefone, SMS = permitir (só o que quiser usar)."
echo "  4. Termux:API -> Acesso a notificações (para ela reagir às suas notificações e músicas)."
echo "Depois digite:  tanya"
