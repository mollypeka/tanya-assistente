"""Documentos (arquivos gerados na hora, lidos de verdade) e ensino guiado.

No ensino, a proposta é escrita à mão no lugar do Claude.
"""

import io

import docx
import pytest

from cerebro import contexto, curto_prazo, db, documentos, embeddings, ensino, longo_prazo


def pdf_com(texto: str) -> bytes:
    """PDF mínimo de uma página."""
    fluxo = f"BT /F1 12 Tf 72 700 Td ({texto}) Tj ET".encode("latin-1")
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    saida, posicoes = bytearray(b"%PDF-1.4\n"), []
    for n, corpo in enumerate(objetos, 1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n" % n + corpo + b"\nendobj\n"
    inicio = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    saida += b"".join(b"%010d 00000 n \n" % p for p in posicoes)
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objetos) + 1, inicio)
    return bytes(saida)


def docx_com(paragrafo: str, celulas: list[str]) -> bytes:
    d = docx.Document()
    d.add_paragraph(paragrafo)
    tabela = d.add_table(rows=1, cols=len(celulas))
    for c, v in zip(tabela.rows[0].cells, celulas):
        c.text = v
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


@pytest.mark.parametrize("nome, dados, esperado", [
    ("a.pdf", pdf_com("O gerador fica no subsolo"), "gerador fica no subsolo"),
    ("a.docx", docx_com("Manual do plantão", ["ramal", "4321"]), "ramal | 4321"),
    ("a.txt", "Atenção às cópias".encode("cp1252"), "Atenção às cópias"),
    ("a.md", "# Título\n\ncorpo".encode(), "# Título"),
    ("a.csv", "nome;ramal\nBruno;4321\n".encode(), "nome: Bruno; ramal: 4321"),
])
def test_extrai_cada_formato(nome, dados, esperado):
    assert esperado in documentos.extrair(nome, dados)[1]


@pytest.mark.parametrize("nome, dados", [
    ("a.exe", b"x"), ("a.pdf", b"isto nao e pdf"), ("a.txt", b"   "),
    ("a.txt", b"x" * (documentos.MAX_BYTES + 1)),
])
def test_recusa(nome, dados):
    with pytest.raises(documentos.DocumentoRecusado):
        documentos.extrair(nome, dados)


def test_divide_sem_perder_texto():
    texto = " ".join(f"palavra{i}" for i in range(2000))
    trechos = documentos.dividir(texto)
    assert all(len(t) <= 1500 for t in trechos)
    assert {p for t in trechos for p in t.split()} >= set(texto.split())


def test_consulta_documento_com_fonte_isolamento_e_exclusao(url, ana, bia):
    with db.como_usuario(ana, url) as c:
        doc, novo = documentos.adicionar(c, "manual.pdf", pdf_com("O gerador fica no subsolo"))
        assert novo and documentos.adicionar(c, "copia.pdf", pdf_com("O gerador fica no subsolo")) == (doc, False)
        cid = curto_prazo.abrir_conversa(c)
    with db.como_usuario(ana, url) as c:  # nova transação: está no banco
        r = contexto.montar(c, cid, "Onde fica o gerador?")
        assert "subsolo" in r["memoria"] and r["fontes"] == ["manual.pdf"] and r["encontrou"]
        assert contexto.montar(c, cid, "Qual a capital do Peru?")["fontes"] == []
    with db.como_usuario(bia, url) as c:
        assert documentos.listar(c) == [] and longo_prazo.lembrar(c, "gerador")["trechos"] == []
        assert documentos.apagar(c, doc) is False
    with db.como_usuario(ana, url) as c:
        assert documentos.apagar(c, doc)
        assert longo_prazo.lembrar(c, "gerador")["encontrou"] is False


def test_apagar_documento_apaga_os_vetores(url, ana):
    class Gerador:
        modelo = "teste"

        def __call__(self, textos, tipo):
            return [[1.0] * 1024 for _ in textos]

    with db.como_usuario(ana, url) as c:
        doc, _ = documentos.adicionar(c, "a.txt", b"conteudo qualquer")
    assert embeddings.indexar(ana, Gerador(), url) == 1
    with db.como_usuario(ana, url) as c:
        r = longo_prazo.lembrar(c, "zzz", vetor=[1.0] * 1024, modelo="teste")
        assert [t["documento"] for t in r["trechos"]] == ["a.txt"]
        documentos.apagar(c, doc)
        assert c.execute("select count(*) as n from embeddings").fetchone()["n"] == 0


def test_ensino_so_vale_depois_de_aprovado(url, ana, bia):
    texto = "Para abrir um chamado, use o portal. Depois ligue no ramal 4321."

    def organizador(t, registros):
        return {"itens": [
            {"titulo": "Chamado", "conteudo": "Chamados são abertos pelo portal",
             "trecho": "use o portal", "conceitos": ["chamado", "portal"]},
            {"titulo": "Inventado", "conteudo": "Há um prazo de 2 dias",
             "trecho": "prazo de 2 dias", "conceitos": []}],
            "relacoes": [{"de": "chamado", "para": "portal"}],
            "duvidas": ["O ramal é obrigatório?"]}

    p = ensino.propor(ana, texto, organizador, url)
    assert [i["titulo"] for i in p["itens"]] == ["Chamado"] and p["duvidas"]
    with db.como_usuario(ana, url) as c:
        assert longo_prazo.lembrar(c, "chamado")["encontrou"] is False
    with db.como_usuario(bia, url) as c:
        assert ensino.aprovar(c, p["id"]) == 0
    with db.como_usuario(ana, url) as c:
        assert ensino.aprovar(c, p["id"]) == 1
        assert ensino.aprovar(c, p["id"]) == 0
        r = longo_prazo.lembrar(c, "O que você aprendeu sobre chamado?")
        assert [k["conteudo"] for k in r["conhecimentos"]] == ["Chamados são abertos pelo portal"]
        assert r["experiencias"][0]["tipo"] == "ensinamento"


def test_rejeitar_ensino_e_recusar_segredo(url, ana):
    vazio = lambda t, r: {"itens": [], "relacoes": [], "duvidas": []}
    p = ensino.propor(ana, "algo", vazio, url)
    with db.como_usuario(ana, url) as c:
        assert ensino.rejeitar(c, p["id"]) and not ensino.rejeitar(c, p["id"])
    with pytest.raises(ValueError):
        ensino.propor(ana, "a senha: abc", vazio, url)
