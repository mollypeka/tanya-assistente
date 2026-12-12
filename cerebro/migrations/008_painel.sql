alter table configuracoes
    add column guardar_memorias boolean not null default true,  -- falso: conversa sem registro
    add column modelo_conversa  text;                           -- nulo: o do servidor
grant delete on execucoes to tanya_app;  -- para "apagar meus dados"
