"""Uma pergunta ao Claude com resposta em JSON no formato pedido (usada em segundo plano).

Precisa de credencial da Anthropic (`ant auth login` ou ANTHROPIC_API_KEY) e gasta créditos.
"""

import json


class FalhaClaude(Exception):
    """O Claude não devolveu um resultado utilizável; nada deve ser alterado."""


def novo_cliente():
    import anthropic

    return anthropic.Anthropic()


def pedir_json(cliente, modelo: str, sistema: str, material: dict, esquema: dict) -> dict:
    import anthropic

    try:
        r = cliente.beta.messages.create(
            model=modelo,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=sistema,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": esquema}},
            messages=[{"role": "user", "content": json.dumps(material, ensure_ascii=False, default=str)}],
        )
    except anthropic.RateLimitError as e:
        raise FalhaClaude("Limite de uso da API atingido.") from e
    except anthropic.APIStatusError as e:
        raise FalhaClaude(f"A API recusou o pedido ({e.status_code}).") from e
    except anthropic.APIConnectionError as e:
        raise FalhaClaude("Sem conexão com a API.") from e
    if r.stop_reason != "end_turn":  # recusa ou resposta cortada
        raise FalhaClaude(f"Resposta incompleta (stop_reason={r.stop_reason}).")
    return json.loads(next(b.text for b in r.content if b.type == "text"))
