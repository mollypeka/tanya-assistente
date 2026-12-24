#!/data/data/com.termux/files/usr/bin/bash
# Liga a Tanya no seu Claude Pro (pelo Claude Code oficial). Rode: bash /sdcard/Download/ligar-claude.sh
# Versão 2: se o Claude não rodar direto no Termux, instala dentro de um Ubuntu (proot) e cria um atalho "claude".

funciona() { timeout 60 claude --version >/dev/null 2>&1; }

echo "== 1/5 Instalando o Claude Code =="
command -v node >/dev/null || pkg install -y nodejs
if ! funciona; then
  npm i -g @anthropic-ai/claude-code --allow-scripts=@anthropic-ai/claude-code 2>/dev/null \
    || npm i -g @anthropic-ai/claude-code
  node "$(npm root -g)/@anthropic-ai/claude-code/install.cjs" 2>/dev/null || true
fi

if funciona; then
  echo "Claude Code rodando direto no Termux."
else
  echo
  echo "== 2/5 O Termux não aceitou o Claude direto. Instalando dentro de um Ubuntu (uns 5 a 10 minutos) =="
  npm uninstall -g @anthropic-ai/claude-code >/dev/null 2>&1 || true
  pkg install -y proot-distro
  proot-distro install ubuntu 2>/dev/null || echo "(Ubuntu já estava instalado)"
  proot-distro login ubuntu -- bash -c \
    "apt-get update -y && apt-get install -y curl ca-certificates && curl -fsSL https://claude.ai/install.sh | bash"
  cat > "$PREFIX/bin/claude" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
# Atalho: roda o Claude Code que está dentro do Ubuntu (proot)
exec proot-distro login ubuntu --shared-tmp -- /root/.local/bin/claude "$@"
EOF
  chmod +x "$PREFIX/bin/claude"
  hash -r
  if funciona; then
    echo "Claude Code instalado no Ubuntu e ligado no comando 'claude'."
  else
    echo "Não consegui instalar o Claude Code. Mande um print desta tela para o Claude no chat."
    exit 1
  fi
fi

echo
echo "== 3/5 Login na sua conta =="
if claude -p "responda só: ok" 2>/dev/null | grep -qi ok; then
  echo "Login já feito."
else
  echo "Vai abrir o Claude. Escolha entrar com a conta do Claude (Pro)."
  echo "Ele mostra um link: abra no navegador, autorize e cole o código aqui."
  echo "Depois de entrar, digite /exit e aperte Enter para continuar."
  read -r -p "Aperte Enter para abrir..." _
  claude || true
fi

echo
echo "== 4/5 Mandando a Tanya usar o Claude primeiro =="
grep -q "IA_CLAUDE_PRIMEIRO" ~/.bashrc || echo 'export IA_CLAUDE_PRIMEIRO=1' >> ~/.bashrc
grep -q "IA_CLAUDE_TEMPO" ~/.bashrc || echo 'export IA_CLAUDE_TEMPO=90' >> ~/.bashrc
export IA_CLAUDE_PRIMEIRO=1 IA_CLAUDE_TEMPO=90

echo
echo "== 5/5 Atualizando a Tanya =="
ZIP=$(ls -t /sdcard/Download/tanya-pro*.zip 2>/dev/null | head -1)
[ -n "$ZIP" ] && unzip -o "$ZIP" -d ~/tanya/ >/dev/null && echo "Tanya atualizada com $ZIP"

echo
if claude -p "responda só: ok" 2>/dev/null | grep -qi ok; then
  echo "Tudo certo! Ligando a Tanya com o Claude..."
  exec tanya
else
  echo "O Claude ainda não respondeu. Rode 'claude', faça o login, e depois rode este script de novo."
fi
