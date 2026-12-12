"""Embeddings (Voyage AI) e busca por significado.

Precisa de VOYAGE_API_KEY. O texto das memórias é enviado à Voyage para gerar os vetores.
Um "gerador" é qualquer objeto com .modelo que, chamado com (textos, tipo), devolve
um vetor de 1024 números por texto: dá para trocar de fornecedor sem mexer no resto.
"""

import json
import os
import urllib.error
import urllib.request

from . import db, orcamento

ENDERECO = "https://api.voyageai.com/v1/embeddings"
MODELO = os.getenv("TANYA_MODELO_EMBEDDINGS", "voyage-4")
DIMENSAO = 1024
# Similaridade de cosseno mínima para valer como lembrança. AINDA NÃO CALIBRADA com o modelo real.
MINIMO = float(os.getenv("TANYA_SIMILARIDADE_MINIMA", "0.4"))
MAX_CARACTERES = 60_000  # por pedido; bem abaixo do limite de tokens da API

# tipo -> (tabela, coluna em embeddings, texto do item, filtro de item válido)
FONTES = {
    "memorias": ("memorias", "memoria_id", "t.conteudo",
                 "t.estado = 'ativa' and (t.expira_em is null or t.expira_em > now())"),
    "conhecimentos": ("conhecimentos", "conhecimento_id", "t.titulo || ': ' || t.conteudo",
                      "t.estado = 'ativa'"),
    "experiencias": ("experiencias", "experiencia_id",
                     "t.resumo || coalesce(' ' || t.contexto, '') || coalesce(' ' || t.resultado, '')",
                     "true"),
    "trechos": ("trechos", "trecho_id", "t.conteudo", "true"),
}


class FalhaEmbeddings(Exception):
    pass


def _enviar(pedido: urllib.request.Request) -> bytes:
    with urllib.request.urlopen(pedido, timeout=60) as r:
        return r.read()


class Voyage:
    def __init__(self, chave: str | None = None, modelo: str = MODELO, enviar=_enviar):
        self._chave = (chave or os.getenv("VOYAGE_API_KEY", "")).strip()
        if not self._chave:
            raise FalhaEmbeddings("VOYAGE_API_KEY não está definida.")
        self.modelo = modelo
        self._enviar = enviar

    def __call__(self, textos: list[str], tipo: str) -> list[list[float]]:
        """tipo: "document" (o que é guardado) ou "query" (a pergunta)."""
        corpo = {"input": textos, "model": self.modelo, "input_type": tipo,
                 "output_dimension": DIMENSAO}
        pedido = urllib.request.Request(
            ENDERECO, data=json.dumps(corpo).encode(), method="POST",
            headers={"Authorization": f"Bearer {self._chave}", "Content-Type": "application/json"})
        try:
            dados = json.loads(self._enviar(pedido))
        except urllib.error.HTTPError as e:
            motivo = {401: "chave recusada", 429: "limite de uso atingido"}.get(e.code, "erro da API")
            raise FalhaEmbeddings(f"Voyage: {motivo} ({e.code}).") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise FalhaEmbeddings("Voyage: sem conexão.") from e
        vetores = [d["embedding"] for d in sorted(dados["data"], key=lambda d: d["index"])]
        if len(vetores) != len(textos) or any(len(v) != DIMENSAO for v in vetores):
            raise FalhaEmbeddings("Voyage: resposta com quantidade ou tamanho inesperado.")
        return vetores


def _literal(vetor: list[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vetor) + "]"


def pendentes(conn, modelo: str, limite: int) -> list[dict]:
    partes, valores = [], []
    for tipo, (tabela, coluna, texto, valido) in FONTES.items():
        partes.append(
            f"select '{tipo}' as tipo, t.id, {texto} as texto from {tabela} t where {valido} "
            f"and not exists (select 1 from embeddings e where e.{coluna} = t.id and e.modelo = %s)")
        valores.append(modelo)
    return conn.execute(" union all ".join(partes) + " limit %s", [*valores, limite]).fetchall()


def indexar(usuario_id, gerador, url: str | None = None, *, lote: int = 64, max_lotes: int = 10) -> int:
    """Gera os vetores que faltam. max_lotes limita o gasto de cada execução."""
    total = 0
    for _ in range(max_lotes):
        with db.como_usuario(usuario_id, url) as conn:
            itens = pendentes(conn, gerador.modelo, lote)
        if not itens:
            break
        tamanho = 0
        for n, item in enumerate(itens):
            tamanho += len(item["texto"])
            if n and tamanho > MAX_CARACTERES:
                itens = itens[:n]
                break
        try:
            orcamento.reservar(usuario_id, "voyage", "indexar", url)
        except orcamento.LimiteAtingido:
            break
        vetores = gerador([i["texto"] for i in itens], "document")  # fora de transação
        with db.como_usuario(usuario_id, url) as conn:
            for item, vetor in zip(itens, vetores):
                tabela, coluna, texto, _ = FONTES[item["tipo"]]
                # só grava se o texto continua o mesmo que foi enviado
                total += conn.execute(
                    f"insert into embeddings ({coluna}, modelo, vetor) "
                    f"select t.id, %s, %s::vector from {tabela} t where t.id = %s and {texto} = %s "
                    "on conflict do nothing",
                    (gerador.modelo, _literal(vetor), item["id"], item["texto"])).rowcount
    return total


def buscar(conn, vetor: list[float], modelo: str, *, limite: int = 8,
           minimo: float = MINIMO) -> dict[str, list[dict]]:
    """Itens mais parecidos de cada tipo, só do usuário da conexão."""
    achados = {}
    for tipo, (tabela, coluna, _, valido) in FONTES.items():
        # "+ 0" força a busca exata. O índice aproximado (HNSW) filtra por usuário só depois
        # de escolher os vizinhos, e com várias contas poderia esconder resultados.
        achados[tipo] = conn.execute(
            f"select * from (select t.*, 1 - ((e.vetor <=> %s::vector) + 0) as similaridade "
            f"from embeddings e join {tabela} t on t.id = e.{coluna} "
            f"where e.modelo = %s and {valido}) r where r.similaridade >= %s "
            "order by r.similaridade desc limit %s",
            (_literal(vetor), modelo, minimo, limite)).fetchall()
    return achados
