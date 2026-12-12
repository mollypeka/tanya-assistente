"""Backup e restauração com pg_dump/pg_restore (os dois precisam estar no PATH ou em PG_BIN)."""

import os
import shutil
import subprocess
from pathlib import Path

from psycopg.conninfo import conninfo_to_dict, make_conninfo

from .db import conectar, url_do_banco


def _rodar(programa: str, url: str, *args: str) -> None:
    pasta = os.getenv("PG_BIN")
    exe = shutil.which(programa, path=pasta) if pasta else shutil.which(programa)
    if not exe:
        raise RuntimeError(f"{programa} não encontrado. Defina PG_BIN com a pasta do PostgreSQL.")
    partes = conninfo_to_dict(url)
    senha = partes.pop("password", None)  # a senha não aparece na lista de processos
    env = {**os.environ, **({"PGPASSWORD": str(senha)} if senha else {})}
    r = subprocess.run([exe, f"--dbname={make_conninfo(**partes)}", *args], env=env,
                       capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"{programa} falhou: {r.stderr.strip()[:2000]}")


def fazer(destino: Path, url: str | None = None) -> None:
    """O arquivo contém dados pessoais: guarde em lugar privado, nunca no Git."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    _rodar("pg_dump", url or url_do_banco(), "--format=custom", f"--file={destino}")


def restaurar(origem: Path, url: str) -> None:
    """Restaura em um banco VAZIO."""
    with conectar(url) as conn:  # papéis não vão no dump
        for papel in ("tanya_app", "tanya_api"):
            conn.execute(
                f"do $$ begin create role {papel} nologin; "
                "exception when duplicate_object then null; end $$"
            )
    _rodar("pg_restore", url, "--exit-on-error", "--single-transaction", str(origem))
