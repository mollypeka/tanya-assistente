#!/data/data/com.termux/files/usr/bin/bash
# Instala a voz Dora (Kokoro-82M, código aberto, licença Apache 2.0) no Termux.
# Rode depois do setup:  bash ~/tanya-assistente/instalar-dora.sh
set -e
REPO="$HOME/tanya-assistente"
DORA="$HOME/tanya/dora"
URL="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"

echo "=============================================="
echo "   Instalando a voz Dora (teste)"
echo "=============================================="

echo ">> 1/4 Programas (onnxruntime, numpy, espeak)..."
if ! pkg install -y python-onnxruntime python-numpy espeak mpv curl; then
  echo "!! Não consegui instalar o onnxruntime no seu celular."
  echo "!! A Dora não vai funcionar aqui. A Tanya continua com as vozes de antes."
  exit 1
fi

echo ">> 2/4 Biblioteca kokoro-onnx..."
pip install --no-deps --ignore-requires-python kokoro-onnx

echo ">> 3/4 Baixando a voz (uns 340 MB, só desta vez)..."
mkdir -p "$DORA"
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  if [ ! -s "$DORA/$f" ]; then
    curl -L --fail --retry 3 -o "$DORA/$f.part" "$URL/$f"
    mv "$DORA/$f.part" "$DORA/$f"
  fi
done

echo ">> 4/4 Atualizando a Tanya e ligando a Dora..."
if [ -d "$REPO/.git" ]; then
  git -C "$REPO" pull --ff-only || true
  cp -f "$REPO/assistente.py" "$REPO/voz.py" "$REPO/personalidade.txt" "$HOME/tanya/"
fi
sed -i '/ASSISTENTE_ESTILO_VOZ/d' ~/.bashrc
echo 'export ASSISTENTE_ESTILO_VOZ="6"' >> ~/.bashrc

echo
echo "Pronto! Testando as vozes (a Dora é o estilo 6, a primeira)..."
cd "$HOME/tanya"
ASSISTENTE_ESTILO_VOZ=6 python assistente.py --testar-voz
echo
echo "Feche e abra o Termux (ou rode: source ~/.bashrc) e use:  tanya"
echo "Para voltar às vozes antigas: sed -i '/ASSISTENTE_ESTILO_VOZ/d' ~/.bashrc"
