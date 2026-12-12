-- Resumo estruturado por conversa (as mensagens originais nunca são apagadas por ele)
alter table conversas alter column resumo type jsonb using resumo::jsonb;
alter table conversas add column resumo_ate bigint not null default 0;

-- Busca por palavras em português (a busca por significado entra na etapa 4)
create index mensagens_texto on mensagens using gin (to_tsvector('portuguese', conteudo));
create index memorias_texto on memorias using gin (to_tsvector('portuguese', conteudo));
create index conhecimentos_texto on conhecimentos
    using gin (to_tsvector('portuguese', titulo || ' ' || conteudo));
create index experiencias_texto on experiencias
    using gin (to_tsvector('portuguese',
               resumo || ' ' || coalesce(contexto, '') || ' ' || coalesce(resultado, '')));
