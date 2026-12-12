"""Comandos de administração:  python -m cerebro <comando>"""

import argparse
import getpass
from pathlib import Path

from . import backup, contas, db, documentos, embeddings, importar_obsidian, manutencao


def _como(nome: str, fazer):
    """Pede a senha: ninguém mexe na conta de outra pessoa por engano."""
    token = contas.entrar(nome, getpass.getpass("Senha: "), dias=1)
    if not token:
        raise SystemExit("Nome ou senha incorretos.")
    try:
        return fazer(contas.usuario_do_token(token))
    finally:
        contas.sair(token)


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m cerebro")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("migrar", help="cria ou atualiza as tabelas")
    sub.add_parser("criar-usuario").add_argument("nome")
    sub.add_parser("acesso-servidor", help="cria o login limitado que o servidor usa no banco")
    imp = sub.add_parser("importar", help="copia um cofre do Obsidian para uma conta")
    imp.add_argument("nome")
    imp.add_argument("cofre", type=Path)
    sub.add_parser("indexar", help="gera os embeddings que faltam (usa VOYAGE_API_KEY)").add_argument("nome")
    doc = sub.add_parser("documento", help="adiciona, lista ou apaga documentos")
    doc.add_argument("acao", choices=["adicionar", "listar", "apagar"])
    doc.add_argument("nome")
    doc.add_argument("alvo", nargs="?", help="arquivo (adicionar) ou id (apagar)")
    sub.add_parser("agendado", help="uma passada de manutenção nas contas em que já é hora")
    sub.add_parser("servir", help="liga a API do cérebro").add_argument("--porta", type=int, default=8765)
    sub.add_parser("backup").add_argument("arquivo", type=Path)
    res = sub.add_parser("restaurar", help="restaura em um banco vazio")
    res.add_argument("arquivo", type=Path)
    a = p.parse_args()

    if a.comando == "migrar":
        print("Aplicadas:", ", ".join(db.migrar()) or "nenhuma (já estava em dia)")
    elif a.comando == "criar-usuario":
        senha = getpass.getpass("Senha: ")
        if senha != getpass.getpass("Repita a senha: "):
            raise SystemExit("As senhas não conferem.")
        contas.criar_usuario(a.nome, senha)
        print("Conta criada.")
    elif a.comando == "acesso-servidor":
        senha = getpass.getpass("Senha do login tanya_servidor: ")
        if senha != getpass.getpass("Repita a senha: "):
            raise SystemExit("As senhas não conferem.")
        contas.criar_acesso_servidor(senha)
        print("Pronto. Para servir, use TANYA_BANCO_URL com o usuário tanya_servidor e essa senha.")
    elif a.comando == "importar":
        def importar(uid):
            with db.como_usuario(uid) as conn:
                print("Importados:", importar_obsidian.importar(conn, a.cofre))

        _como(a.nome, importar)
    elif a.comando == "indexar":
        try:
            gerador = embeddings.Voyage()
            print("Vetores gerados:", _como(a.nome, lambda uid: embeddings.indexar(uid, gerador)))
        except embeddings.FalhaEmbeddings as e:
            raise SystemExit(str(e))
    elif a.comando == "documento":
        if a.acao != "listar" and not a.alvo:
            raise SystemExit("Informe o arquivo ou o id.")

        def agir(uid):
            with db.como_usuario(uid) as conn:
                if a.acao == "listar":
                    for d in documentos.listar(conn):
                        print(d["id"], d["nome"], f"({d['trechos']} trechos)")
                elif a.acao == "apagar":
                    print("Apagado." if documentos.apagar(conn, a.alvo) else "Não encontrado.")
                else:
                    arquivo = Path(a.alvo)
                    if arquivo.stat().st_size > documentos.MAX_BYTES:
                        raise documentos.DocumentoRecusado("Arquivo maior que 20 MB.")
                    _, novo = documentos.adicionar(conn, arquivo.name, arquivo.read_bytes())
                    print("Adicionado." if novo else "Esse conteúdo já estava guardado.")

        try:
            _como(a.nome, agir)
        except documentos.DocumentoRecusado as e:
            raise SystemExit(str(e))
    elif a.comando == "agendado":
        # tarefa do administrador do banco: não usa IA e não precisa de senhas
        with db.conectar() as conn:
            ids = [r["id"] for r in conn.execute("select id from usuarios order by criado_em")]
        for uid in ids:
            try:
                r = manutencao.executar(uid)
                print(uid, "sem nada a fazer agora" if r is None else r)
            except Exception as e:  # uma conta com erro não impede as outras
                print(uid, "falhou:", type(e).__name__)
    elif a.comando == "servir":
        from . import api

        api.servir(a.porta)
    elif a.comando == "backup":
        backup.fazer(a.arquivo)
        print(f"Backup salvo em {a.arquivo}")
    elif a.comando == "restaurar":
        backup.restaurar(a.arquivo, db.url_do_banco())
        print("Restaurado.")


if __name__ == "__main__":
    main()
