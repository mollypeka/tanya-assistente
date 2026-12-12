create index trechos_texto on trechos using gin (to_tsvector('portuguese', conteudo));

-- Um ensino só vira conhecimento depois que o usuário aprova
create table ensinos (
    id         uuid primary key default gen_random_uuid(),
    usuario_id uuid not null default app_usuario() references usuarios on delete cascade,
    texto      text not null,
    proposta   jsonb not null,
    estado     text not null default 'pendente' check (estado in ('pendente', 'aprovado', 'rejeitado')),
    criado_em  timestamptz not null default now()
);
alter table ensinos enable row level security;
create policy dono on ensinos using (usuario_id = app_usuario()) with check (usuario_id = app_usuario());
grant select, insert, update, delete on ensinos to tanya_app;
