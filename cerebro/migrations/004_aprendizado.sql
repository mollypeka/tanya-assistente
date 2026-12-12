-- O que cada usuário autoriza
create table configuracoes (
    usuario_id            uuid primary key default app_usuario() references usuarios on delete cascade,
    aprendizado_automatico boolean not null default true
);
alter table configuracoes enable row level security;
create policy dono on configuracoes using (usuario_id = app_usuario())
    with check (usuario_id = app_usuario());
grant select, insert, update, delete on configuracoes to tanya_app;

alter table correcoes
    add column proposta text not null default '',
    add column trecho text,
    add column conhecimento_antigo_id uuid,
    add foreign key (usuario_id, conhecimento_antigo_id)
        references conhecimentos (usuario_id, id) on delete cascade;

-- apagar uma memória leva junto as correções e experiências que repetem o conteúdo dela
alter table correcoes
    drop constraint correcoes_usuario_id_memoria_antiga_id_fkey,
    drop constraint correcoes_usuario_id_memoria_nova_id_fkey,
    add foreign key (usuario_id, memoria_antiga_id)
        references memorias (usuario_id, id) on delete cascade,
    add foreign key (usuario_id, memoria_nova_id)
        references memorias (usuario_id, id) on delete cascade;

alter table experiencias
    add column memoria_id uuid,
    add foreign key (usuario_id, memoria_id) references memorias (usuario_id, id) on delete cascade;
