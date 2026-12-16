#!/usr/bin/env bash
# O CÉREBRO GRANDE da Tanya, pronto numa máquina alugada com GPU grande (Linux).
# Deixa o Ollama servindo um modelo aberto grande com o nome "tanya", para o PC se conectar por um túnel SSH.
#
# Como usar (na máquina alugada, veja servidor/LEIA-ME.md para onde alugar e qual modelo):
#   export TANYA_MODELO_BASE=qwen3:32b     # troque pelo que couber na sua GPU (tabela no LEIA-ME)
#   bash provisao-servidor.sh
# Depois, no SEU PC:  powershell servidor\conectar.ps1 usuario@IP-do-servidor
set -e

MODELO_BASE="${TANYA_MODELO_BASE:-qwen3:32b}"   # o cérebro aberto grande; escolha pela sua GPU (LEIA-ME)
CTX="${TANYA_CTX:-32768}"                        # memória de trabalho (tokens)

echo "===== cérebro grande da Tanya: começou $(date) ====="
echo "modelo base: $MODELO_BASE   contexto: $CTX"

# 1. Ollama (só na máquina local do servidor; a segurança é o túnel SSH, não exponha à internet)
if ! command -v ollama >/dev/null 2>&1; then
  echo "instalando o Ollama..."
  curl -fsSL https://ollama.com/install.sh | sh
fi
# sobe o serviço se não estiver de pé (fica em 127.0.0.1:11434 — o túnel SSH alcança isso)
if ! curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  nohup ollama serve >/tmp/ollama-tanya.log 2>&1 &
  for i in $(seq 1 30); do curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break; sleep 1; done
fi

# 2. puxar o cérebro grande
echo "puxando $MODELO_BASE (pode demorar: são muitos GB)..."
ollama pull "$MODELO_BASE"

# 3. criar o modelo "tanya" a partir dele.
#    A personalidade e as notas dela o app manda em CADA conversa (montar_sistema no assistente.py),
#    então aqui o "tanya" é só o cérebro grande com a memória de trabalho certa.
printf 'FROM %s\nPARAMETER num_ctx %s\n' "$MODELO_BASE" "$CTX" > /tmp/Modelfile.tanya
ollama create tanya -f /tmp/Modelfile.tanya

echo
echo "modelos no servidor:"; ollama list
echo
echo "===== pronto $(date) ====="
echo "No SEU PC, abra o túnel e ligue a Tanya no cérebro grande:"
echo "  powershell -ExecutionPolicy Bypass -File servidor\\conectar.ps1 usuario@IP-do-servidor"
echo "ou na mão:  ssh -N -L 11434:localhost:11434 usuario@IP   (deixe aberto)"
echo "            e rode a Tanya com  TANYA_MODELO=tanya"
