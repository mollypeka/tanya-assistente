"""Atalhos: pedidos que a Tanya responde NA HORA, sem esperar a IA.

1. Atalhos fixos: horas, data, bateria, lanterna, abrir app, tocar música, volume.
2. Atalhos aprendidos: quando você pede a mesma coisa do mesmo jeito e ela faz a mesma ação 2 vezes,
   ela guarda. Da 3ª vez em diante faz direto (só ações seguras; ligar, SMS, terminal e instalar nunca).
   Os aprendidos ficam em ~/tanya/.atalhos.json e no cofre ("Atalhos.md"). Para esquecer um:
   "Tanya, esquece o atalho <frase>".
"""

import datetime
import json
import random
import re
import unicodedata
from pathlib import Path

PASTA = Path(__file__).resolve().parent
ARQ = PASTA / ".atalhos.json"
SEGURAS = {"abrir_app", "youtube", "musica", "abrir_site", "mapa", "lanterna", "volume", "brilho", "bateria",
           "vibrar", "configuracoes", "timer", "pesquisar"}
VEZES_PARA_APRENDER = 2
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
OK = ["Feito.", "Pronto.", "Tá feito.", "Já foi.", "Pronto, Comandante."]


def normalizar(texto: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", (texto or "").lower()) if unicodedata.category(c) != "Mn")
    t = re.sub(r"\b(tanya|tania|tanha|tanja|degurechaff|por favor|pfv|ai|ae|ei|oi|agora|pra mim|para mim|"
               r"rapidinho|rapido|logo|ja|ai sim|aqui)\b", " ", t)
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def _horas() -> str:
    a = datetime.datetime.now()
    return f"São {a.hour}:{a.minute:02d}." if a.hour != 1 else f"É 1:{a.minute:02d}."


def _data() -> str:
    h = datetime.date.today()
    return f"Hoje é {DIAS[h.weekday()]}, {h.day} de {MESES[h.month - 1]}."


# (regex sobre o texto normalizado, função que devolve (ação, args) ou texto pronto)
FIXOS = [
    (r"^(que|q) horas? (sao|e|eh)( agora)?$|^horas$|^me (diz|fala) (as|a) horas?$", lambda m: _horas()),
    (r"^(que|q) dia (e|eh) hoje$|^(qual|que) (e )?a data( de hoje)?$|^hoje e que dia$", lambda m: _data()),
    (r"^(como (esta|ta)|quanto (tem|ta|esta)) (a )?bateria$|^bateria$", lambda m: ("bateria", [])),
    (r"^(liga|acende|ligar|acender) (a )?lanterna$", lambda m: ("lanterna", ["liga"])),
    (r"^(desliga|apaga|desligar|apagar) (a )?lanterna$", lambda m: ("lanterna", ["desliga"])),
    (r"^(abre|abrir|abra) (o |a )?(app |aplicativo )?(do |da )?([a-z0-9 ]{2,30})$", lambda m: ("abrir_app", [m.group(5)])),
    (r"^(toca|tocar|toque|bota|coloca|poe) (a musica |musica |o som |som )?(de |do |da )?(.{2,60})$",
     lambda m: ("musica", [m.group(4)])),
    (r"^volume (no |em |pra |para )?(maximo|max|cem|100)$", lambda m: ("volume", ["100"])),
    (r"^volume (no |em |pra |para )?(\d{1,3})( por cento)?$", lambda m: ("volume", [m.group(2)])),
    (r"^(tira o som|sem som|muta|mudo|volume (no )?zero)$", lambda m: ("volume", ["0"])),
]


class Atalhos:
    def __init__(self, arq: Path = ARQ):
        self.arq = arq
        self.dados = {"vistos": {}, "aprendidos": {}}
        try:
            self.dados.update(json.loads(arq.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def salvar(self) -> None:
        try:
            self.arq.write_text(json.dumps(self.dados, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def procurar(self, texto: str):
        """Devolve None (vai para a IA), um texto pronto, ou (ação, args, fala)."""
        t = normalizar(texto)
        if not t or len(t) > 80:
            return None
        m = re.match(r"^esquece (o )?atalho (.+)$", t)
        if m:
            alvo = normalizar(m.group(2))
            if self.dados["aprendidos"].pop(alvo, None):
                self.salvar()
                return f"Esqueci o atalho \"{alvo}\"."
            return None
        aprendido = self.dados["aprendidos"].get(t)
        if aprendido:
            return aprendido["acao"], aprendido["args"], aprendido.get("fala") or random.choice(OK)
        for padrao, fazer in FIXOS:
            m = re.match(padrao, t)
            if m:
                r = fazer(m)
                if isinstance(r, str):
                    return r
                nome, args = r
                if nome == "abrir_app" and len(args[0].split()) > 3:
                    return None  # frase grande demais: deixa a IA entender
                return nome, args, ""
        return None

    def observar(self, texto: str, acoes_feitas: list, fala: str) -> str | None:
        """Depois que a IA respondeu: se foi uma ação segura, conta; na 2ª vez igual, vira atalho."""
        t = normalizar(texto)
        if not t or len(t) > 60 or len(acoes_feitas) != 1:
            return None
        nome, args = acoes_feitas[0]
        if nome not in SEGURAS or t in self.dados["aprendidos"]:
            return None
        chave = json.dumps([nome, args], ensure_ascii=False)
        vistos = self.dados["vistos"].setdefault(t, {})
        vistos[chave] = vistos.get(chave, 0) + 1
        if len(self.dados["vistos"]) > 300:
            self.dados["vistos"].pop(next(iter(self.dados["vistos"])))
        if vistos[chave] >= VEZES_PARA_APRENDER:
            self.dados["aprendidos"][t] = {"acao": nome, "args": args, "fala": (fala or "")[:120]}
            self.dados["vistos"].pop(t, None)
            self.salvar()
            return t
        self.salvar()
        return None

    def resumo(self) -> str:
        linhas = ["# Atalhos", "", "Pedidos que eu faço na hora, sem pensar (aprendi porque você pediu igual mais de uma vez).",
                  "Para esquecer: \"Tanya, esquece o atalho <frase>\".", ""]
        for frase, a in self.dados["aprendidos"].items():
            linhas.append(f"- \"{frase}\" -> {a['acao']}: {' | '.join(a['args'])}")
        return "\n".join(linhas)
