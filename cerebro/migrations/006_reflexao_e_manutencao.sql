alter table configuracoes
    add column manutencao_ativa   boolean not null default true,
    add column reflexao_ativa     boolean not null default true,
    add column intervalo_horas    int not null default 24 check (intervalo_horas >= 1),
    add column limite_claude_dia  int not null default 50 check (limite_claude_dia >= 0),
    add column limite_voyage_dia  int not null default 500 check (limite_voyage_dia >= 0);

alter table conversas add column refletido_ate bigint not null default 0;

-- cada pedido pago a um serviço externo
create table uso_api (
    id         bigint generated always as identity primary key,
    usuario_id uuid not null default app_usuario() references usuarios on delete cascade,
    servico    text not null check (servico in ('claude', 'voyage')),
    finalidade text not null,
    criado_em  timestamptz not null default now()
);
create index uso_api_recente on uso_api (usuario_id, servico, criado_em);

create table execucoes (
    id           bigint generated always as identity primary key,
    usuario_id   uuid not null default app_usuario() references usuarios on delete cascade,
    tarefa       text not null,
    iniciada_em  timestamptz not null default now(),
    terminada_em timestamptz,
    resultado    jsonb,
    erro         text
);
create index execucoes_recentes on execucoes (usuario_id, tarefa, iniciada_em desc);

-- sugestões que o usuário aceita ou ignora; nada muda sozinho
create table recomendacoes (
    id         uuid primary key default gen_random_uuid(),
    usuario_id uuid not null default app_usuario() references usuarios on delete cascade,
    tipo       text not null check (tipo in ('duplicata', 'conflito', 'antiga', 'desatualizada', 'lembrar')),
    memoria_a  uuid,
    memoria_b  uuid,
    detalhe    text not null,
    estado     text not null default 'pendente' check (estado in ('pendente', 'aceita', 'ignorada')),
    criada_em  timestamptz not null default now(),
    foreign key (usuario_id, memoria_a) references memorias (usuario_id, id) on delete cascade,
    foreign key (usuario_id, memoria_b) references memorias (usuario_id, id) on delete cascade
);
-- o que já foi ignorado não volta a ser sugerido
create unique index recomendacoes_sem_repetir on recomendacoes
    (usuario_id, tipo, coalesce(memoria_a::text, md5(detalhe)), coalesce(memoria_b::text, ''));

do $$
declare t text;
begin
    foreach t in array array['uso_api', 'execucoes', 'recomendacoes'] loop
        execute format('alter table %I enable row level security', t);
        execute format('create policy dono on %I using (usuario_id = app_usuario())
                        with check (usuario_id = app_usuario())', t);
    end loop;
end $$;
-- o registro de uso só cresce: o app não apaga nem altera
grant select, insert on uso_api to tanya_app;
grant select, insert, update on execucoes to tanya_app;
grant select, insert, update, delete on recomendacoes to tanya_app;
