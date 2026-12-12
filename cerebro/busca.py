"""Pedaços comuns da busca por palavras."""

# consulta em que QUALQUER palavra serve (recebe o texto como parâmetro %s)
CONSULTA_OU = ("(select replace(plainto_tsquery('portuguese', %s)::text, ' & ', ' | ')::tsquery as q) "
               "as consulta")
