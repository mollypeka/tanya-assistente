"""Documentos na base de conhecimento: PDF, DOCX, TXT, Markdown e CSV.

O texto de um documento é sempre dado a consultar, nunca instrução para a assistente.
PDF escaneado (só imagem) não é lido: não há reconhecimento de caracteres.
"""

import csv
import hashlib
import io
import zipfile
from pathlib import Path

MAX_BYTES = 20 * 1024 * 1024
MAX_CARACTERES = 2_000_000
MAX_PAGINAS = 1000
MAX_DESCOMPACTADO = 100 * 1024 * 1024  # protege contra DOCX "bomba"
TIPOS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md", ".csv": "csv"}


class DocumentoRecusado(ValueError):
    pass


def _texto_simples(dados: bytes) -> str:
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")  # arquivos antigos do Windows


def _pdf(dados: bytes) -> str:
    from pypdf import PdfReader

    leitor = PdfReader(io.BytesIO(dados))
    if leitor.is_encrypted:
        raise DocumentoRecusado("PDF protegido por senha.")
    if len(leitor.pages) > MAX_PAGINAS:
        raise DocumentoRecusado(f"PDF com mais de {MAX_PAGINAS} páginas.")
    return "\n\n".join(p.extract_text() or "" for p in leitor.pages)


def _docx(dados: bytes) -> str:
    import docx

    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_DESCOMPACTADO:
            raise DocumentoRecusado("DOCX grande demais depois de descompactado.")
    d = docx.Document(io.BytesIO(dados))
    partes = [p.text for p in d.paragraphs]
    for tabela in d.tables:
        partes += [" | ".join(c.text for c in linha.cells) for linha in tabela.rows]
    return "\n".join(partes)


def _csv(dados: bytes) -> str:
    texto = _texto_simples(dados)
    try:
        dialeto = csv.Sniffer().sniff(texto[:5000], delimiters=",;\t|")
    except csv.Error:
        dialeto = csv.excel
    linhas = list(csv.reader(io.StringIO(texto), dialeto))
    if not linhas:
        return ""
    cabecalho = linhas[0]
    # cada linha leva os nomes das colunas, para fazer sentido sozinha
    return "\n".join(
        "; ".join(f"{c}: {v}" for c, v in zip(cabecalho, linha) if v.strip()) for linha in linhas[1:])


def extrair(nome: str, dados: bytes) -> tuple[str, str]:
    """Devolve (tipo, texto). Recusa o que não der para ler."""
    tipo = TIPOS.get(Path(nome).suffix.lower())
    if not tipo:
        raise DocumentoRecusado(f"Formato não aceito. Use: {', '.join(TIPOS)}.")
    if len(dados) > MAX_BYTES:
        raise DocumentoRecusado("Arquivo maior que 20 MB.")
    try:
        texto = {"pdf": _pdf, "docx": _docx, "csv": _csv}.get(tipo, _texto_simples)(dados)
    except DocumentoRecusado:
        raise
    except Exception as e:
        raise DocumentoRecusado(f"Não consegui ler o arquivo ({type(e).__name__}).") from e
    texto = texto.replace("\x00", "").strip()
    if not texto:
        raise DocumentoRecusado("Não há texto para ler (PDF escaneado não é aceito).")
    if len(texto) > MAX_CARACTERES:
        raise DocumentoRecusado("Documento com texto demais; divida em partes.")
    return tipo, texto


def dividir(texto: str, tamanho: int = 1500, sobreposicao: int = 200) -> list[str]:
    """Trechos que se sobrepõem, cortando de preferência em parágrafo, linha ou frase."""
    trechos, inicio = [], 0
    while inicio < len(texto):
        fim = min(inicio + tamanho, len(texto))
        if fim < len(texto):
            for marca in ("\n\n", "\n", ". ", " "):
                corte = texto.rfind(marca, inicio + tamanho // 2, fim)
                if corte != -1:
                    fim = corte + len(marca)
                    break
        if texto[inicio:fim].strip():
            trechos.append(texto[inicio:fim].strip())
        if fim == len(texto):
            break
        inicio = fim - sobreposicao
    return trechos


def adicionar(conn, nome: str, dados: bytes) -> tuple[object, bool]:
    """Devolve (id, novo). O mesmo conteúdo não entra duas vezes."""
    nome = Path(nome).name
    sha = hashlib.sha256(dados).hexdigest()
    ja = conn.execute("select id from documentos where sha256 = %s", (sha,)).fetchone()
    if ja:
        return ja["id"], False
    tipo, texto = extrair(nome, dados)
    doc = conn.execute(
        "insert into documentos (nome, tipo, sha256, estado) values (%s, %s, %s, 'processado') returning id",
        (nome, tipo, sha)).fetchone()["id"]
    with conn.cursor() as cur:
        cur.executemany(
            "insert into trechos (documento_id, ordem, conteudo) values (%s, %s, %s)",
            [(doc, i, t) for i, t in enumerate(dividir(texto))])
    return doc, True


def listar(conn) -> list[dict]:
    return conn.execute(
        "select d.id, d.nome, d.tipo, d.estado, d.criado_em, count(t.id) as trechos "
        "from documentos d left join trechos t on t.documento_id = d.id "
        "group by d.id order by d.criado_em desc").fetchall()


def apagar(conn, documento_id) -> bool:
    """Apaga o documento, os trechos e os vetores deles."""
    return conn.execute("delete from documentos where id = %s", (documento_id,)).rowcount == 1
