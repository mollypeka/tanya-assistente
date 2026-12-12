# Cérebro da Tanya

Banco de dados das memórias. **A Tanya (`assistente.py`) ainda não usa este banco**:
a ligação entre os dois é feita nas etapas seguintes.

## O que há (etapa 2)
- Tabelas com migrações versionadas em `cerebro/migrations/`
- Contas com senha e token; cada conta só enxerga os próprios dados (RLS do PostgreSQL)
- Memórias: criar, listar, editar, arquivar, apagar, relacionar, validade e histórico
- Importação do cofre do Obsidian (só leitura; Skills ficam para a etapa 6)
- Backup e restauração

## O que há (etapa 3)
- Curto prazo (`curto_prazo.py`): conversa atual dentro de um orçamento de tokens,
  retomada de assunto e resumo estruturado sem apagar as mensagens
- Longo prazo (`longo_prazo.py`): busca por palavras, categoria e período
  ("ontem", "semana passada", "mês passado")
- Episódica (`experiencias.py`): acontecimentos ligados em sequência
- `contexto.py`: escolhe o que enviar ao modelo

Ainda não há: busca por significado (etapa 4), registro automático do que é dito
(etapas 5, 7 e 8) nem ligação com o `assistente.py`.

O resumo de conversas longas (`resumidor.py`) usa a API do Claude
(`claude-opus-5-5`, ou `TANYA_MODELO_RESUMO`). Precisa de `ant auth login` ou
`ANTHROPIC_API_KEY` e gasta créditos. **Ainda não foi testado contra a API real.**
Há limite por chamada, mas não um limite de gasto por dia (etapa 7).

## Instalar e testar (PowerShell, Python 3.12)
```powershell
py -3.12 -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
```
```powershell
.venv\Scripts\python -m pytest tests -q
```

## Usar com um banco de verdade
Precisa de PostgreSQL 15+ com pgvector. Defina `TANYA_BANCO_URL` e rode:
```powershell
.venv\Scripts\python -m cerebro migrar
```
Outros comandos: `criar-usuario NOME`, `importar NOME PASTA_DO_COFRE`,
`backup ARQUIVO`, `restaurar ARQUIVO` (em banco vazio).

O `pgserver` dos testes serve só para testar, não para guardar suas memórias.

## Limites atuais
- A conexão usada pelo programa é a dona do banco e troca para o papel restrito
  `tanya_app` a cada operação. Antes de expor na internet (etapa 11), usar um
  login sem privilégios.
- Não há limite de tentativas de login (etapa 11).
- Sem criptografia própria dos textos; use um servidor com disco cifrado.
