# Mente coletiva da Tanya

A Tanya do PC e a do celular dividem a mesma mente: o cofre do Obsidian dela é um
repositório git **privado** no GitHub. O código fica neste repositório (público); a mente,
com tudo o que ela sabe sobre você, fica só no repositório privado.

| Quando | O que ela faz |
| --- | --- |
| Ao ligar | Puxa o que a outra Tanya aprendeu (`git pull`) |
| Depois de cada conversa | Guarda e envia em segundo plano (`commit` + `push`) |
| Ao desligar | Envia o que faltou |
| Sem internet | Guarda no aparelho e envia na próxima vez |

As notas só crescem. Se as duas aprenderem ao mesmo tempo, o git junta as duas versões
(`merge=union` no `.gitattributes` do cofre) em vez de dar conflito.

## O que fica na mente

- `Tanya.md`, `Comandante.md`, `Estado.md`: quem ela é, o que sabe de você, o humor dela.
- `Conhecimento/`, `Opiniões/`, `Reflexões/`, `Diário/`, `Skills/`: o que ela aprende.
- `Aprendizado/aulas.jsonl`: o caderno de aulas. Cada conversa vira uma linha (pedido,
  resposta, quem respondeu, aparelho, nota, correção). É o material dos treinos do cérebro.

O cérebro (os arquivos do modelo no Ollama, de 3 a 7 GB) não vai para o git: é grande demais
e fica guardado em cada aparelho.

## Ligar no PC

O cofre fica em `Cerebro-Tanya/`. Para ligar ao repositório privado (uma vez):

```
git -C Cerebro-Tanya remote add origin https://github.com/<usuário>/tanya-mente.git
git -C Cerebro-Tanya push -u origin main
```

## Ligar no celular (Termux)

```
pkg install git
git clone https://github.com/<usuário>/tanya-mente.git ~/storage/shared/Obsidian/Tanya
```

Para o git do Termux enviar para um repositório privado, ele precisa de acesso à sua conta
do GitHub. A forma mais simples é o `gh auth login` (`pkg install gh`).

`TANYA_MENTE_SYNC=0` desliga a sincronização.
