"""Cópia do cérebro da Tanya na nuvem (Google Drive, grátis até 15 GB) usando o rclone.

Configurar uma vez no Termux:
  pkg install rclone
  rclone config        ->  n (novo), nome: drive, tipo: drive, Enter nas perguntas, e autorize no navegador
Depois a Tanya sozinha:
  - ao ligar: traz do Drive o que for mais novo (ex.: notas que você editou no PC)
  - a cada hora e ao desligar: manda para o Drive o que mudou no celular
Pasta no Drive: TANYA_NUVEM (padrão  drive:Tanya-Cerebro)
"""

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path


def destino() -> str:
    return os.getenv("TANYA_NUVEM", "drive:Tanya-Cerebro").strip()


def configurada() -> bool:
    if not shutil.which("rclone") or os.getenv("TANYA_NUVEM", "x").strip() == "0":
        return False
    remoto = destino().split(":", 1)[0] + ":"
    try:
        r = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return remoto in r.stdout.split()


def _copiar(origem: str, alvo: str) -> bool:
    try:
        r = subprocess.run(["rclone", "copy", "--update", "--exclude", ".obsidian/workspace*", origem, alvo],
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            print(f"  [nuvem] erro: {r.stderr.strip()[:200]}")
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"  [nuvem] erro: {e}")
        return False


def baixar(cofre: Path) -> None:
    if _copiar(destino(), str(cofre)):
        print(f"  [nuvem] cérebro atualizado a partir de {destino()}")


def enviar(cofre: Path) -> None:
    if _copiar(str(cofre), destino()):
        print(f"  [nuvem] cérebro salvo em {destino()}")


def iniciar(cofre: Path, intervalo_min: float = 60) -> bool:
    if not configurada():
        return False
    baixar(cofre)

    def laco():
        while True:
            time.sleep(intervalo_min * 60)
            enviar(cofre)
    threading.Thread(target=laco, daemon=True).start()
    return True
