"""Leva o cérebro da Tanya (personalidade, instruções, memória e aulas) para a pasta Tanya-Pro do Drive.
Roda no backup diário. Dados pessoais: ficam só no Drive, nunca no repositório público."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import assistente

PROJETO = Path(__file__).resolve().parent


def levar(destino: Path) -> int:
    assistente.MODO_TEXTO = True
    cerebro = destino / "cerebro"
    cerebro.mkdir(parents=True, exist_ok=True)
    (cerebro / "instrucoes.md").write_text(assistente.montar_sistema(), encoding="utf-8")
    memoria = cerebro / "memoria"
    shutil.copytree(assistente.COFRE, memoria, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(".git", ".obsidian", ".trash"))
    return sum(1 for f in memoria.rglob("*") if f.is_file())


if __name__ == "__main__":
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else "G:/Meu Drive/Tanya-Pro")
    if not destino.is_dir():
        print("Tanya-Pro não encontrada no Drive; nada a fazer.")
        raise SystemExit(0)
    print(f"cérebro levado: {levar(destino)} arquivos de memória")
    aulas = destino / "aprendizado" / "preparar_aulas.py"
    python = Path(os.environ.get("USERPROFILE", "")) / ".tanya-treino" / "venv" / "Scripts" / "python.exe"
    if aulas.exists() and python.exists():
        subprocess.run([str(python), str(aulas), str(PROJETO)], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                       "PYTHONIOENCODING": "utf-8"}, check=False)
