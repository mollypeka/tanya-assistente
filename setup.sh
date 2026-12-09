#!/data/data/com.termux/files/usr/bin/bash
# Instala a Tanya do zero, sozinho. No Termux, rode:
#   pkg install -y curl && bash <(curl -fsSL https://raw.githubusercontent.com/mollypeka/tanya-assistente/main/setup.sh)
set -e
REPO="https://github.com/mollypeka/tanya-assistente"
PASTA="$HOME/tanya-assistente"

echo "=============================================="
echo "   Instalando a Major Tanya Degurechaff"
echo "=============================================="

echo ">> 1/4 Baixando a Tanya do GitHub..."
pkg install -y git >/dev/null
if [ -d "$PASTA/.git" ]; then
  git -C "$PASTA" pull --ff-only
else
  rm -rf "$PASTA"
  git clone "$REPO" "$PASTA"
fi

echo ">> 2/4 Instalando os programas (pode levar alguns minutos)..."
bash "$PASTA/instalar-celular.sh"

echo ">> 3/4 Chave grátis do Gemini"
touch ~/.bashrc
TROCAR="s"
if grep -q "GEMINI_API_KEY" ~/.bashrc; then
  read -r -p "   Já existe uma chave do Gemini. Quer trocar? (s/N): " TROCAR < /dev/tty || TROCAR="n"
fi
if [ "$TROCAR" = "s" ] || [ "$TROCAR" = "S" ]; then
  echo "   Vou abrir o site do Google. Toque em 'Get API key' > 'Create API key' e copie a chave."
  termux-open-url "https://aistudio.google.com" 2>/dev/null || echo "   Abra no navegador: https://aistudio.google.com"
  CHAVE=""
  while [ -z "$CHAVE" ]; do
    read -r -p "   Volte aqui, cole a chave e aperte Enter: " CHAVE < /dev/tty
    CHAVE=$(printf '%s' "$CHAVE" | tr -d ' \r\n"')
  done
  case "$CHAVE" in
    AIza*) ;;
    *) echo "   Aviso: chaves do Gemini costumam começar com 'AIza'. Vou salvar mesmo assim." ;;
  esac
  # tira chaves antigas (inclusive as pagas) e salva a nova
  sed -i '/ANTHROPIC_API_KEY/d;/OPENAI_API_KEY/d;/GEMINI_API_KEY/d' ~/.bashrc
  echo "export GEMINI_API_KEY=\"$CHAVE\"" >> ~/.bashrc
  echo "   Chave salva (termina em ...${CHAVE: -4})."
fi

echo ">> 4/4 Pronto! Abrindo a Tanya no modo digitado."
echo "   Da próxima vez é só digitar:  tanya   (ou  tanya --texto)"
echo "=============================================="
set +e
unset ANTHROPIC_API_KEY OPENAI_API_KEY
source ~/.bashrc
exec tanya --texto < /dev/tty
