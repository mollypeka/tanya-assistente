"""Memória por tarefa: a Tanya escolhe que partes da memória mandar para a IA conforme o tipo do pedido,
e aprende com o tempo.

Para que serve: mandar a memória inteira em toda frase deixa a resposta lenta (a IA lê mais, e as IAs
grátis têm limite de tokens por minuto). Aqui ela:
1. Descobre o TIPO do pedido (conversa, celular, pessoas, tecnologia, pesquisa, código, estudo) pelas
   palavras, e com o tempo aprende palavras novas de cada tipo (pelas ações que ela acabou fazendo).
2. Monta o prompt só com as SEÇÕES que aquele tipo precisa.
3. Depois de responder, confere quais seções foram úteis de verdade e ajusta: seção que nunca serve para
   um tipo sai; seção que sempre serve entra.
4. Diz se o pedido é RÁPIDO (vai para a IA mais rápida) ou PESADO (vai para a IA mais forte).

Tudo fica em ~/tanya/.memoria_tarefa.json e um resumo legível vai para o cofre ("Memória por tarefa.md").
"""

import json
import math
import re
import time
import unicodedata
from pathlib import Path

PASTA = Path(__file__).resolve().parent
ARQ = PASTA / ".memoria_tarefa.json"

TIPOS = {
    "conversa": [],
    "celular": ["abre", "abrir", "abra", "lanterna", "volume", "brilho", "alarme", "despert", "timer", "cronometr",
                "lembrete", "lembra", "toca", "tocar", "musica", "youtube", "spotify", "papel de parede", "wallpaper",
                "configura", "bluetooth", "foto", "print", "tela", "vibra", "copia", "bateria", "notifica",
                "aplicativo", "app ", "desliga", "liga a", "liga o", "aumenta", "abaixa"],
    "pessoas": ["mensagem", "zap", "whatsapp", "manda", "mande", "responde", "responder", "contato", "ligar pra",
                "liga pra", "ligar para", "sms", "telefone", "numero de", "instagram", "insta", "telegram", "chamada"],
    "tecnologia": ["rede", " ip", "ping", "dns", "porta", "nmap", "kali", "terminal", "comando", "pacote",
                   "instala", "pkg", "pip ", "linux", "servidor", "roteador", "wi-fi", "wifi", "hack", "seguranca",
                   "firewall", "proxy", "vpn", "ssh", "termux", "ferramenta"],
    "pesquisa": ["pesquisa", "procura", "noticia", "preco", "quanto custa", "clima", "previsao", "cotacao",
                 "dolar", "resultado", "placar", "quem e", "quem foi", "quando foi", "o que aconteceu", "atual",
                 "hoje", "lancamento"],
    "codigo": ["codigo", "programa", "python", "script", "melhora voce", "se melhorar", "melhore voce",
               "melhorar voce", "bug", "funcao", "apk", "kotlin", "javascript", "html", "sistema", "corrige voce",
               "modifica voce", "se modificar"],
    "estudo": ["aprende", "aprenda", "estuda", "estude", "ensina", "explica", "significa", "significado",
               "palavra", "curiosidade", "como funciona", "por que", "porque o", "historia"],
}
# pedidos simples vão para a IA mais rápida; os pesados para a mais forte
RAPIDOS = {"conversa", "celular", "pessoas"}

SECOES = ["eu", "comandante", "estado", "reflexao", "skills_catalogo", "skills_trechos", "notas",
          "aprendizado", "acoes", "regras_cerebro"]
PADRAO = {
    "conversa": {"eu", "comandante", "estado", "aprendizado", "regras_cerebro", "notas"},
    "celular": {"comandante", "acoes"},
    "pessoas": {"comandante", "acoes", "notas"},
    "tecnologia": {"comandante", "acoes", "notas", "skills_catalogo", "skills_trechos"},
    "pesquisa": {"comandante", "acoes", "notas"},
    "codigo": {"comandante", "acoes", "notas", "skills_catalogo", "skills_trechos"},
    "estudo": {"eu", "comandante", "aprendizado", "notas", "regras_cerebro", "acoes"},
}
# sem isto o tipo não funciona: nunca sai, mesmo que o aprendizado diga que "não serviu"
ESSENCIAIS = {
    "celular": {"acoes"}, "pessoas": {"acoes"}, "tecnologia": {"acoes"}, "pesquisa": {"acoes"},
    "codigo": {"acoes"}, "estudo": set(), "conversa": set(),
}
# qual tipo cada ação revela (é o "gabarito" para ela aprender as palavras de cada tipo)
ACAO_TIPO = {
    "abrir_app": "celular", "pesquisar": "pesquisa", "youtube": "celular", "musica": "celular",
    "abrir_site": "celular", "mapa": "celular", "alarme": "celular", "timer": "celular", "lembrete": "celular",
    "lanterna": "celular", "volume": "celular", "brilho": "celular", "copiar": "celular",
    "ler_copiado": "celular", "bateria": "celular", "notificacoes": "pessoas", "vibrar": "celular",
    "configuracoes": "celular", "ver_imagem": "celular", "tirar_foto": "celular", "celular": "celular",
    "aprender_tarefa": "celular", "habilidades_celular": "celular",
    "whatsapp": "pessoas", "contato": "pessoas", "ligar": "pessoas", "sms": "pessoas",
    "pesquisar_web": "pesquisa", "ler_site": "pesquisa",
    "rede_info": "tecnologia", "ping": "tecnologia", "dns": "tecnologia", "rota": "tecnologia",
    "dispositivos_rede": "tecnologia", "portas": "tecnologia", "terminal": "tecnologia",
    "buscar_pacote": "tecnologia", "instalar": "tecnologia",
    "melhorar_se": "codigo", "instalar_skill": "codigo", "listar_skills": "codigo", "remover_skill": "codigo",
}
VAZIAS = set("""para pelo pela como mais mas porque quando onde voce voces isso esse essa este esta estou
estava tenho tinha sobre entao aqui agora muito pouco qual quais quem tudo nada ainda fazer faz fala falar
quero queria pode podia seria sera tanya major comandante favor obrigado obrigada voce""".split())


def sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


def palavras(texto: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]{4,}", sem_acento(texto))} - VAZIAS


class MemoriaTarefa:
    def __init__(self, arq: Path = ARQ):
        self.arq = arq
        self.dados = {"pesos": {}, "uso": {}, "n": 0, "acertos": 0}
        try:
            self.dados.update(json.loads(arq.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    # ---------------- 1. tipo do pedido ----------------
    def pontos(self, texto: str) -> dict:
        t = " " + sem_acento(texto) + " "
        ws = palavras(texto)
        pts = {}
        for tipo, chaves in TIPOS.items():
            p = sum(2.0 for c in chaves if c in t)
            aprendidas = self.dados["pesos"].get(tipo, {})
            total = sum(aprendidas.values()) or 1
            # palavra aprendida: vale mais quanto mais vezes apareceu nesse tipo (e menos se é comum a todos)
            for w in ws:
                c = aprendidas.get(w, 0)
                if c >= 2:
                    outros = sum(self.dados["pesos"].get(o, {}).get(w, 0) for o in TIPOS if o != tipo)
                    p += min(1.5, math.log1p(c) * c / (c + outros + 1) * 1.2) * (1 if total > 5 else 0.5)
            pts[tipo] = p
        return pts

    def tipo(self, texto: str) -> str:
        pts = self.pontos(texto)
        melhor = max(pts, key=pts.get)
        return melhor if pts[melhor] >= 1.5 else "conversa"

    def rapido(self, tipo: str, texto: str = "") -> bool:
        return tipo in RAPIDOS and len(texto) < 220

    # ---------------- 2. seções da memória ----------------
    def secoes(self, tipo: str) -> set:
        escolhidas = set(PADRAO.get(tipo, PADRAO["conversa"]))
        uso = self.dados["uso"].get(tipo, {})
        for sec, (media, n) in uso.items():
            if sec not in SECOES:
                continue
            if n >= 5 and media >= 0.6:
                escolhidas.add(sec)  # aprendeu que serve
            elif n >= 10 and media < 0.1 and sec not in ESSENCIAIS.get(tipo, set()):
                escolhidas.discard(sec)  # aprendeu que nunca serve para esse tipo
        return escolhidas

    # ---------------- 3. aprender depois da resposta ----------------
    def aprender(self, texto: str, tipo_previsto: str, acoes_feitas: list, resposta: str,
                 conteudos: dict) -> str:
        """conteudos: {seção: texto que foi no prompt}. Devolve o tipo "real" (pelo que ela acabou fazendo)."""
        tipos_acao = [ACAO_TIPO[a] for a in acoes_feitas if a in ACAO_TIPO]
        real = max(set(tipos_acao), key=tipos_acao.count) if tipos_acao else tipo_previsto
        self.dados["n"] += 1
        self.dados["acertos"] += int(real == tipo_previsto)
        # palavras do pedido passam a "puxar" para o tipo real
        if tipos_acao or tipo_previsto != "conversa":
            pesos = self.dados["pesos"].setdefault(real, {})
            for w in palavras(texto):
                pesos[w] = min(pesos.get(w, 0) + 1, 50)
            if len(pesos) > 600:  # esquece as palavras mais fracas
                for w, _ in sorted(pesos.items(), key=lambda x: x[1])[:100]:
                    pesos.pop(w, None)
        # cada seção que foi junto: serviu ou não?
        resp = palavras(resposta)
        uso = self.dados["uso"].setdefault(real, {})
        for sec, conteudo in conteudos.items():
            if sec in ("eu", "estado", "reflexao", "regras_cerebro") or not conteudo:
                continue  # essas moldam o jeito dela; não dá para medir por palavras
            if sec == "acoes":
                serviu = bool(acoes_feitas)
            else:
                comum = (palavras(conteudo) - palavras(texto)) & resp
                serviu = len(comum) >= (1 if sec == "comandante" else 2)
            media, n = uso.get(sec, (0.5, 0))
            uso[sec] = (round(media * 0.8 + (0.2 if serviu else 0.0), 3), n + 1)
        self.salvar()
        return real

    def salvar(self) -> None:
        try:
            self.arq.write_text(json.dumps(self.dados, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def resumo(self) -> str:
        n, ac = self.dados["n"], self.dados["acertos"]
        linhas = [f"# Memória por tarefa", "",
                  f"Pedidos vistos: {n}. Acertei o tipo de primeira em {round(100 * ac / n) if n else 0}%.", ""]
        for tipo in TIPOS:
            top = sorted(self.dados["pesos"].get(tipo, {}).items(), key=lambda x: -x[1])[:12]
            usa = ", ".join(sorted(self.secoes(tipo)))
            linhas.append(f"## {tipo} ({'rápido' if tipo in RAPIDOS else 'pesado'})")
            linhas.append(f"- memória que eu uso: {usa}")
            if top:
                linhas.append("- palavras que aprendi: " + ", ".join(w for w, _ in top))
            linhas.append("")
        return "\n".join(linhas)


_global = None


def memoria() -> MemoriaTarefa:
    global _global
    if _global is None:
        _global = MemoriaTarefa()
    return _global


def acoes_resumidas(instrucoes: str) -> str:
    """Versão curta das ações (só os nomes), para pedidos de conversa: ela ainda sabe que pode agir."""
    nomes = re.findall(r"<acao>([a-z_]+)", instrucoes or "")
    if not nomes:
        return ""
    unicos = list(dict.fromkeys(nomes))
    return ("Você pode agir no celular dele escrevendo no FIM da resposta <acao>nome: argumento</acao>. "
            "Ações: " + ", ".join(unicos) + ". (Se precisar de uma, use; ligar, sms, terminal e instalar "
            "ele confirma antes.)")
