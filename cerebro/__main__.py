"""Comandos de administração:  python -m cerebro <comando>"""

import argparse
import getpass
from pathlib import Path

from . import backup, contas, db, embeddings, importar_obsidian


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
    imp = sub.add_parser("importar", help="copia um cofre do Obsidian para uma conta")
    imp.add_argument("nome")
    imp.add_argument("cofre", type=Path)
    sub.add_parser("indexar", help="gera os embeddings que faltam (usa VOYAGE_API_KEY)").add_argument("nome")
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
    elif a.comando == "backup":
        backup.fazer(a.arquivo)
        print(f"Backup salvo em {a.arquivo}")
    elif a.comando == "restaurar":
        backup.restaurar(a.arquivo, db.url_do_banco())
        print("Restaurado.")


if __name__ == "__main__":
    main()
