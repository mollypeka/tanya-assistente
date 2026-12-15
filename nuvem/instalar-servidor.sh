#!/usr/bin/env bash
# Instala o cérebro da Tanya num servidor Ubuntu (ex.: Oracle Cloud gratuito).
# Rode no servidor, dentro da pasta do programa:
#   bash nuvem/instalar-servidor.sh ~/tanya.dump     (com o backup do PC)
#   bash nuvem/instalar-servidor.sh                  (banco novo, vazio)
# Nada fica aberto para a internet: o acesso é só pela sua rede Tailscale.
set -euo pipefail
PASTA="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP="${1:-}"
ENV=/etc/tanya/cerebro.env
cd "$PASTA"

echo "== memória extra (swap), para máquinas pequenas como a e2-micro gratuita do Google"
if [ "$(awk '/MemTotal/ {print $2}' /proc/meminfo)" -lt 2000000 ] && ! sudo swapon --show | grep -q .; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== pacotes"
sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip ca-certificates curl
command -v docker >/dev/null || curl -fsSL https://get.docker.com | sudo sh
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh

echo "== segredos (ficam só em $ENV, que só o administrador lê)"
if ! sudo test -f "$ENV"; then
  echo "Para a senha do banco, use só letras, números e - _ @"
  read -rsp "Crie uma senha para o banco: " SENHA_BANCO; echo
  read -rsp "Cole a GEMINI_API_KEY (não aparece na tela): " CHAVE; echo
  read -rsp "Cole a OPENROUTER_API_KEY (opcional, Enter para pular): " CHAVE_OR; echo
  if [[ ! "$SENHA_BANCO" =~ ^[A-Za-z0-9@_-]{8,}$ ]]; then
    echo "Senha inválida: pelo menos 8 caracteres, só letras, números e - _ @"; exit 1
  fi
  SENHA_URL="${SENHA_BANCO//@/%40}"
  sudo install -d -m 700 /etc/tanya
  printf '%s\n' "POSTGRES_PASSWORD=$SENHA_BANCO" \
    "TANYA_BANCO_URL=postgresql://tanya:$SENHA_URL@127.0.0.1:5432/tanya" \
    "TANYA_PROVEDOR=cadeia" "GEMINI_API_KEY=$CHAVE" \
    ${CHAVE_OR:+"OPENROUTER_API_KEY=$CHAVE_OR"} | sudo tee "$ENV" >/dev/null
  sudo chmod 600 "$ENV"
  unset SENHA_BANCO SENHA_URL CHAVE CHAVE_OR
fi

echo "== banco (só em 127.0.0.1)"
if ! sudo docker ps -a --format '{{.Names}}' | grep -qx tanya-banco; then
  sudo sh -c "grep '^POSTGRES_PASSWORD=' $ENV > /etc/tanya/pg.env && chmod 600 /etc/tanya/pg.env"
  sudo docker run -d --name tanya-banco --restart unless-stopped \
    --env-file /etc/tanya/pg.env -e POSTGRES_USER=tanya -e POSTGRES_DB=tanya \
    -p 127.0.0.1:5432:5432 -v tanya-dados:/var/lib/postgresql/data pgvector/pgvector:pg16
  echo -n "esperando o banco ficar pronto"
  sleep 5
  until sudo docker exec tanya-banco pg_isready -U tanya -d tanya >/dev/null 2>&1; do echo -n .; sleep 2; done
  sleep 3; echo
fi

echo "== programa"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements-cerebro.txt

rodar() { sudo env $(sudo cat "$ENV" | xargs) "$@"; }

if [ -n "$BACKUP" ]; then
  echo "== restaurando $BACKUP"
  for papel in tanya_app tanya_api; do
    sudo docker exec tanya-banco psql -U tanya -d tanya -q -v ON_ERROR_STOP=1 -c \
      "do \$\$ begin create role $papel nologin; exception when duplicate_object then null; end \$\$"
  done
  sudo docker exec -i tanya-banco pg_restore -U tanya -d tanya --exit-on-error --single-transaction < "$BACKUP"
fi
rodar .venv/bin/python -m cerebro migrar

echo "== serviço que liga sozinho"
sudo tee /etc/systemd/system/tanya-cerebro.service >/dev/null <<EOF
[Unit]
Description=Cerebro da Tanya
After=docker.service network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PASTA
EnvironmentFile=$ENV
ExecStart=$PASTA/.venv/bin/python -m cerebro servir --porta 8765
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now tanya-cerebro
sleep 3
curl -fsS http://127.0.0.1:8765/saude && echo "  <- cérebro respondendo"

echo "== Tailscale (abra o link que aparecer e entre com a MESMA conta do celular)"
sudo tailscale up
sudo tailscale serve --bg 8765
echo
echo "Pronto. Endereço para abrir no celular (só funciona nos seus aparelhos do Tailscale):"
tailscale serve status
