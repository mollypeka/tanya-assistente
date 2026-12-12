"""Copia o cofre do Obsidian para o banco. Só LÊ o cofre; pode rodar várias vezes.

Skills/ fica de fora por enquanto (entra com os documentos, na etapa 6).
"""

import datetime
import re
from pathlib import Path

from . import memorias

DATA_NOTA = re.compile(r"^- (?:\((\d{4}-\d{2}-\d{2})\) )?(.+)$")
DIARIO = re.compile(r"^- \*\*(\d{2}:\d{2})\*\* Comandante: (.*)$")


def _linhas(arq: Path) -> list[str]:
    return arq.read_text(encoding="utf-8", errors="replace").splitlines()


def _itens(arq: Path) -> list[str]:
    return [m.group(2).strip() for l in _linhas(arq) if (m := DATA_NOTA.match(l))]


def _conhecimento(conn, titulo, conteudo, categoria, fonte) -> int:
    return conn.execute(
        "insert into conhecimentos (titulo, conteudo, categoria, fonte) values (%s, %s, %s, %s) "
        "on conflict do nothing",
        (titulo, conteudo, categoria, fonte),
    ).rowcount


def _diario(conn, arq: Path) -> int:
    try:
        dia = datetime.date.fromisoformat(arq.stem)
    except ValueError:
        return 0
    entradas = []  # [hora, fala, resposta]
    for linha in _linhas(arq):
        if m := DIARIO.match(linha):
            entradas.append([m.group(1), m.group(2), ""])
        elif entradas and linha.startswith("  - Tanya: "):
            entradas[-1][2] = linha.removeprefix("  - Tanya: ")
    total = 0
    for hora, fala, resposta in entradas:
        quando = datetime.datetime.combine(dia, datetime.time.fromisoformat(hora)).astimezone()
        total += conn.execute(
            "insert into experiencias (tipo, resumo, resultado, origem, ocorrida_em) "
            "values ('conversa', %s, %s, %s, %s) on conflict do nothing",
            (fala, resposta or None, f"obsidian:Diário/{arq.name}", quando),
        ).rowcount
    return total


def importar(conn, cofre: Path) -> dict[str, int]:
    """Devolve quantos registros NOVOS foram criados de cada tipo."""
    if not cofre.is_dir():
        raise FileNotFoundError(f"Cofre não encontrado: {cofre}")
    total = {"memorias": 0, "conhecimentos": 0, "experiencias": 0, "reflexoes": 0}

    comandante = cofre / "Comandante.md"
    if comandante.exists():
        for fato in _itens(comandante):
            # inclui os que já foram arquivados: reimportar não ressuscita memória
            ja = conn.execute(
                "select 1 from memorias where chave = md5(lower(%s::text))", (" ".join(fato.split()),)
            ).fetchone()
            if not ja:
                memorias.criar(conn, fato, "fato_usuario", "obsidian:Comandante.md", confianca=0.7)
                total["memorias"] += 1

    for pasta, categoria in (("Conhecimento", "nota"), ("Opiniões", "opiniao_assistente")):
        for arq in sorted((cofre / pasta).glob("*.md")):
            for item in _itens(arq):
                total["conhecimentos"] += _conhecimento(
                    conn, arq.stem, item, categoria, f"obsidian:{pasta}/{arq.name}"
                )

    tanya = cofre / "Tanya.md"
    if tanya.exists():
        for l in _linhas(tanya):
            m = DATA_NOTA.match(l)
            if m and m.group(1):  # só as linhas datadas são descobertas dela
                total["conhecimentos"] += _conhecimento(
                    conn, "Tanya", m.group(2), "identidade", "obsidian:Tanya.md"
                )

    for arq in sorted((cofre / "Diário").glob("*.md")):
        total["experiencias"] += _diario(conn, arq)

    for arq in sorted((cofre / "Reflexões").glob("*.md")):
        texto = arq.read_text(encoding="utf-8", errors="replace")
        for bloco in re.split(r"^## ", texto, flags=re.M)[1:]:
            total["reflexoes"] += conn.execute(
                "insert into reflexoes (conteudo, origem) values (%s, %s) on conflict do nothing",
                (bloco.strip(), f"obsidian:Reflexões/{arq.name}"),
            ).rowcount
    return total
