"""Mente coletiva da Tanya: o cofre dela é um repositório git PRIVADO, o mesmo no PC e no celular.

- Ao ligar, ela puxa o que a outra Tanya aprendeu (git pull).
- Depois de cada conversa e de cada reflexão, ela guarda e envia o que aprendeu (commit + push),
  em segundo plano, sem travar a conversa.
- Sem internet nada se perde: fica guardado no aparelho e sobe na próxima vez.
- As notas são Markdown que só crescem: se as duas aprenderem ao mesmo tempo, o git junta as
  duas versões (merge=union) em vez de dar conflito.

Para ligar: o cofre precisa ser um clone do repositório privado (veja MENTE.md).
TANYA_MENTE_SYNC=0 desliga a sincronização.
"""

import datetime
import os
import subprocess
import threading
from pathlib import Path

ATRIBUTOS = "*.md merge=union\n*.jsonl merge=union\n*.txt merge=union\n"
_trava = threading.Lock()


def ativa(cofre: Path) -> bool:
    return (cofre / ".git").exists() and os.getenv("TANYA_MENTE_SYNC", "1").strip() != "0"


def _git(cofre: Path, *args: str, rodar=subprocess.run, tempo: int = 60):
    # quem escreve na mente é a Tanya de cada aparelho, não uma pessoa
    return rodar(["git", "-C", str(cofre), "-c", "user.name=Tanya", "-c", "user.email=tanya@mente.local",
                  *args], capture_output=True, text=True, timeout=tempo,
                 encoding="utf-8", errors="replace")


def preparar(cofre: Path) -> None:
    arq = cofre / ".gitattributes"
    if not arq.exists():
        arq.write_text(ATRIBUTOS, encoding="utf-8")


def tem_remoto(cofre: Path, rodar=subprocess.run) -> bool:
    try:
        return bool(_git(cofre, "remote", rodar=rodar, tempo=10).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


def _ramo(cofre: Path, rodar=subprocess.run) -> str:
    return _git(cofre, "rev-parse", "--abbrev-ref", "HEAD", rodar=rodar, tempo=10).stdout.strip() or "main"


def puxar(cofre: Path, rodar=subprocess.run) -> str:
    """Traz o que a outra Tanya aprendeu. Devolve uma frase para mostrar na tela."""
    if not ativa(cofre):
        return ""
    preparar(cofre)
    if not tem_remoto(cofre, rodar):
        return "mente só neste aparelho (sem repositório remoto)"
    try:
        guardar(cofre, "antes de sincronizar", rodar=rodar, enviar=False)  # nada local fica de fora
        ramos = _git(cofre, "ls-remote", "--heads", "origin", rodar=rodar)
        if ramos.returncode == 0 and not ramos.stdout.strip():
            return "mente nova: será enviada no fim da conversa"
        r = _git(cofre, "pull", "--rebase", "--autostash", "-q", "origin", _ramo(cofre, rodar), rodar=rodar)
    except (OSError, subprocess.SubprocessError) as e:
        return f"não consegui sincronizar agora ({e})"
    if r.returncode != 0:
        _git(cofre, "rebase", "--abort", rodar=rodar)  # nunca deixa o cofre no meio de uma junção
        return f"sem sincronizar agora: {(r.stderr or r.stdout).strip()[:200]}"
    return "mente atualizada"


def guardar(cofre: Path, motivo: str, aparelho: str = "", rodar=subprocess.run, enviar: bool = True) -> bool:
    """Guarda o que mudou no cofre. Com enviar=True, também manda para o repositório remoto."""
    if not ativa(cofre):
        return False
    with _trava:
        try:
            preparar(cofre)
            _git(cofre, "add", "-A", rodar=rodar)
            if _git(cofre, "diff", "--cached", "--quiet", rodar=rodar).returncode != 0:
                quando = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                _git(cofre, "commit", "-q", "-m", f"{aparelho or 'Tanya'}: {motivo} ({quando})", rodar=rodar)
            if enviar and tem_remoto(cofre, rodar):
                ramos = _git(cofre, "ls-remote", "--heads", "origin", rodar=rodar)
                if ramos.returncode != 0:
                    return False  # sem internet: fica guardado aqui; sobe na próxima
                if ramos.stdout.strip():  # o repositório já tem a mente: junta antes de enviar
                    r = _git(cofre, "pull", "--rebase", "--autostash", "-q", "origin", _ramo(cofre, rodar),
                             rodar=rodar)
                    if r.returncode != 0:
                        _git(cofre, "rebase", "--abort", rodar=rodar)
                        return False
                return _git(cofre, "push", "-q", "-u", "origin", "HEAD", rodar=rodar).returncode == 0
            return True
        except (OSError, subprocess.SubprocessError):
            return False


def guardar_em_segundo_plano(cofre: Path, motivo: str, aparelho: str = "") -> threading.Thread | None:
    if not ativa(cofre):
        return None
    t = threading.Thread(target=guardar, args=(cofre, motivo, aparelho), daemon=True)
    t.start()
    return t
