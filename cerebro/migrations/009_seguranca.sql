-- Papel do servidor: só o necessário para contas e auditoria. O login de verdade é criado
-- por "python -m cerebro acesso-servidor" e entra neste papel e em tanya_app.
do $$
begin
    create role tanya_api nologin;
exception when duplicate_object or unique_violation then null;
end $$;

grant usage on schema public to tanya_api;
grant select, insert, delete on usuarios to tanya_api;
grant select, insert, delete on tokens to tanya_api;

-- o que foi feito na conta, sem o conteúdo. Ninguém altera nem apaga pelo aplicativo.
create table auditoria (
    id         bigint generated always as identity primary key,
    usuario_id uuid references usuarios on delete set null,
    acao       text not null,
    ip         text,
    criado_em  timestamptz not null default now()
);
create index auditoria_recente on auditoria (usuario_id, criado_em desc);
alter table auditoria enable row level security;
create policy dono on auditoria for select using (usuario_id = app_usuario());
create policy servidor on auditoria to tanya_api using (true) with check (true);
grant select, insert on auditoria to tanya_api;
grant select on auditoria to tanya_app;
