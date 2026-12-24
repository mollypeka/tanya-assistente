"""Os olhos da Tanya: ela olha imagens do celular e entende o que tem nelas (pelo Gemini).

De onde ela pega as imagens (precisa ter rodado termux-setup-storage):
  print     capturas de tela  -> tire um print de QUALQUER app e ela vê
  zap       imagens recebidas no WhatsApp
  telegram  imagens do Telegram
  camera    fotos da câmera
  download  pasta Download
  ultima    a mais nova de todas essas
Também pode tirar uma foto na hora (termux-camera-photo).

As imagens vão para o Gemini (Google) para serem analisadas.
Ajustes (~/.bashrc):
  ASSISTENTE_VER_PRINTS=0   não comenta sozinha os prints novos
  ASSISTENTE_VER_ZAP=1      comenta sozinha as imagens novas que chegam no WhatsApp (padrão: só quando você pede)
"""

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

RAIZ = Path.home() / "storage" / "shared"
PASTAS = {
    "print": ["DCIM/Screenshots", "Pictures/Screenshots"],
    "zap": ["Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images",
            "Android/media/com.whatsapp.w4b/WhatsApp Business/Media/WhatsApp Business Images",
            "WhatsApp/Media/WhatsApp Images"],
    "telegram": ["Pictures/Telegram", "Telegram/Telegram Images", "Android/media/org.telegram.messenger/Telegram/Telegram Images"],
    "camera": ["DCIM/Camera"],
    "download": ["Download"],
}
EXTENSOES = {".jpg", ".jpeg", ".png", ".webp"}
SINONIMOS = {"whatsapp": "zap", "wpp": "zap", "zapzap": "zap", "tela": "print", "captura": "print",
             "screenshot": "print", "foto": "camera", "câmera": "camera", "galeria": "camera",
             "downloads": "download", "baixados": "download", "mais nova": "ultima", "última": "ultima"}

PEDIDO = ("Descreva esta imagem em português do Brasil, de forma objetiva: o que aparece, textos importantes "
          "(transcreva o essencial), contexto e qualquer detalhe útil para dar uma opinião ou um palpite. "
          "Se for conversa, print de app ou documento, resuma o que está acontecendo. "
          "Não identifique pessoas reais pelo rosto; descreva só o que se vê.")


def _pastas(fonte: str) -> list[Path]:
    fonte = SINONIMOS.get(fonte.strip().lower(), fonte.strip().lower()) or "ultima"
    nomes = [p for lista in PASTAS.values() for p in lista] if fonte == "ultima" else PASTAS.get(fonte, [])
    return [RAIZ / n for n in nomes if (RAIZ / n).is_dir()]


def imagens(fonte: str = "ultima", desde: float = 0.0) -> list[Path]:
    """Imagens da fonte, da mais nova para a mais velha (só as mais novas que 'desde')."""
    achadas = []
    for pasta in _pastas(fonte):
        try:
            for arq in pasta.iterdir():
                if arq.suffix.lower() in EXTENSOES and not arq.name.startswith("."):
                    t = arq.stat().st_mtime
                    if t > desde:
                        achadas.append((t, arq))
        except OSError:
            continue
    return [a for _, a in sorted(achadas, reverse=True)]


def ultima(fonte: str = "ultima") -> Path | None:
    lista = imagens(fonte)
    return lista[0] if lista else None


def _reduzir(arq: Path) -> tuple[bytes, str]:
    """Imagem menor (até 1280 px) sobe rápido. Usa o ffmpeg se tiver; senão manda a original."""
    if shutil.which("ffmpeg"):
        saida = Path(tempfile.gettempdir()) / "tanya_olhar.jpg"
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(arq),
                            "-vf", "scale='min(1280,iw)':-2", "-q:v", "4", str(saida)],
                           capture_output=True, timeout=60)
        if r.returncode == 0 and saida.exists():
            dados = saida.read_bytes()
            saida.unlink(missing_ok=True)
            return dados, "image/jpeg"
    tipo = {".png": "image/png", ".webp": "image/webp"}.get(arq.suffix.lower(), "image/jpeg")
    return arq.read_bytes(), tipo


def descrever(arq: Path, pergunta: str = "", modelos: list[str] | None = None) -> str:
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if not chave:
        return "(sem GEMINI_API_KEY: não consigo enxergar imagens)"
    dados, tipo = _reduzir(arq)
    texto = PEDIDO + (f"\nO usuário quer saber: {pergunta}" if pergunta else "")
    corpo = json.dumps({"contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": tipo, "data": base64.b64encode(dados).decode()}}, {"text": texto}]}],
        "generationConfig": {"temperature": 0.2}}).encode()
    erros = []
    for modelo in dict.fromkeys(modelos or ["gemini-3.5-flash-lite"]):
        pedido = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent", corpo,
            {"x-goog-api-key": chave, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=60) as r:
                resp = json.loads(r.read().decode())
            partes = (resp.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
            resposta = "".join(p.get("text", "") for p in partes).strip()
            if resposta:
                return resposta
        except Exception as e:
            erros.append(f"{modelo}: {e}")
    return "(não consegui analisar a imagem: " + "; ".join(erros)[:300] + ")"


def tirar_foto(camera: str = "tras") -> Path | None:
    if not shutil.which("termux-camera-photo"):
        return None
    arq = Path(tempfile.gettempdir()) / f"tanya_foto_{int(time.time())}.jpg"
    num = "1" if camera.strip().lower() in ("frente", "frontal", "selfie", "1") else "0"
    subprocess.run(["termux-camera-photo", "-c", num, str(arq)], capture_output=True, timeout=40)
    return arq if arq.exists() and arq.stat().st_size > 1000 else None


def olhar(fonte: str = "ultima", pergunta: str = "", modelos: list[str] | None = None) -> str:
    """Para a ação ver_imagem: acha a imagem e devolve a descrição (vai para o cérebro responder)."""
    arq = ultima(fonte)
    if not arq:
        if not RAIZ.exists():
            return "Não tenho acesso às suas pastas. Rode termux-setup-storage no Termux e permita."
        return f"Não achei nenhuma imagem em '{fonte}'."
    idade = int((time.time() - arq.stat().st_mtime) / 60)
    quando = "agora há pouco" if idade < 2 else f"há {idade} minutos" if idade < 120 else f"há {idade // 60} horas"
    return f"Imagem '{arq.name}' (de {fonte}, salva {quando}):\n{descrever(arq, pergunta, modelos)}"
