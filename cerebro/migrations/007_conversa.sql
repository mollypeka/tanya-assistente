-- As respostas faladas têm limite próprio, separado do trabalho em segundo plano.
alter table configuracoes add column limite_conversa_dia int not null default 200
    check (limite_conversa_dia >= 0);
alter table configuracoes alter column limite_claude_dia set default 200;
alter table uso_api drop constraint uso_api_servico_check;
alter table uso_api add constraint uso_api_servico_check check (servico in ('claude', 'voyage', 'conversa'));
