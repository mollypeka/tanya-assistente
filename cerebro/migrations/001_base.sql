-- Estrutura inicial do cérebro. Exige PostgreSQL 15 ou mais novo, com pgvector.
-- Não edite depois de aplicada: crie 002_..., 003_...

create extension if not exists vector;

-- Papel sem login e sem privilégio especial. Todo acesso aos dados de um usuário
-- passa por ele, para as regras de isolamento (RLS) valerem.
do $$
begin
    create role tanya_app nologin;
exception when duplicate_object then null;
end $$;

create function app_usuario() returns uuid language sql stable as
$$ select nullif(current_setting('app.usuario_id', true), '')::uuid $$;

create function marcar_atualizacao() returns trigger language plpgsql as
$$ begin new.atualizada_em := now(); return new; end $$;

-- ---------------- contas (o papel tanya_app não enxerga) ----------------
create table usuarios (
    id         uuid primary key default gen_random_uuid(),
    nome       text not null check (btrim(nome) <> ''),
    sal        bytea not null,
    senha_hash bytea not null,
    criado_em  timestamptz not null default now()
);
create unique index usuarios_nome_uk on usuarios (lower(nome));

create table tokens (
    token_hash bytea primary key,
    usuario_id uuid not null references usuarios on delete cascade,
    criado_em  timestamptz not null default now(),
    expira_em  timestamptz not null
);

-- ---------------- conversas ----------------
create table sessoes (
    id           uuid primary key default gen_random_uuid(),
    usuario_id   uuid not null default app_usuario() references usuarios on delete cascade,
    dispositivo  text,
    iniciada_em  timestamptz not null default now(),
    encerrada_em timestamptz,
    unique (usuario_id, id)
);

create table conversas (
    id          uuid primary key default gen_random_uuid(),
    usuario_id  uuid not null default app_usuario() references usuarios on delete cascade,
    sessao_id   uuid,
    titulo      text,
    resumo      text,
    iniciada_em timestamptz not null default now(),
    unique (usuario_id, id),
    foreign key (usuario_id, sessao_id) references sessoes (usuario_id, id)
        on delete set null (sessao_id)
);
create index conversas_recentes on conversas (usuario_id, iniciada_em desc);

create table mensagens (
    id          uuid primary key default gen_random_uuid(),
    usuario_id  uuid not null default app_usuario() references usuarios on delete cascade,
    conversa_id uuid not null,
    ordem       bigint generated always as identity,
    papel       text not null check (papel in ('usuario', 'assistente')),
    conteudo    text not null,
    criada_em   timestamptz not null default now(),
    unique (usuario_id, id),
    foreign key (usuario_id, conversa_id) references conversas (usuario_id, id) on delete cascade
);
create index mensagens_conversa on mensagens (usuario_id, conversa_id, ordem);

-- ---------------- memórias ----------------
create table memorias (
    id            uuid primary key default gen_random_uuid(),
    usuario_id    uuid not null default app_usuario() references usuarios on delete cascade,
    conteudo      text not null check (btrim(conteudo) <> ''),
    chave         text generated always as
                  (md5(lower(regexp_replace(btrim(conteudo), '\s+', ' ', 'g')))) stored,
    categoria     text not null check (categoria in
                  ('fato_usuario', 'preferencia', 'assunto', 'projeto', 'ensinamento',
                   'correcao', 'objetivo', 'conhecimento', 'contexto')),
    origem        text not null,
    mensagem_id   uuid,
    confianca     real not null default 0.5 check (confianca between 0 and 1),
    importancia   smallint not null default 3 check (importancia between 1 and 5),
    estado        text not null default 'ativa'
                  check (estado in ('ativa', 'desatualizada', 'arquivada')),
    expira_em     timestamptz,
    criada_em     timestamptz not null default now(),
    atualizada_em timestamptz not null default now(),
    unique (usuario_id, id),
    foreign key (usuario_id, mensagem_id) references mensagens (usuario_id, id)
        on delete set null (mensagem_id)
);
create unique index memorias_sem_duplicata on memorias (usuario_id, chave) where estado = 'ativa';
create index memorias_lista on memorias (usuario_id, estado, categoria, importancia desc);

create table memoria_relacoes (
    usuario_id uuid not null default app_usuario() references usuarios on delete cascade,
    de_id      uuid not null,
    para_id    uuid not null,
    tipo       text not null check (tipo in ('relacionada', 'substitui', 'contradiz')),
    primary key (usuario_id, de_id, para_id, tipo),
    check (de_id <> para_id),
    foreign key (usuario_id, de_id) references memorias (usuario_id, id) on delete cascade,
    foreign key (usuario_id, para_id) references memorias (usuario_id, id) on delete cascade
);

-- ---------------- experiências ----------------
create table experiencias (
    id          uuid primary key default gen_random_uuid(),
    usuario_id  uuid not null default app_usuario() references usuarios on delete cascade,
    tipo        text not null check (tipo in
                ('conversa', 'ensinamento', 'correcao', 'projeto_iniciado',
                 'decisao', 'tarefa_concluida', 'preferencia')),
    resumo      text not null,
    contexto    text,
    resultado   text,
    pessoas     text[] not null default '{}',
    projetos    text[] not null default '{}',
    anterior_id uuid,
    origem      text not null,
    ocorrida_em timestamptz not null default now(),
    unique (usuario_id, id),
    foreign key (usuario_id, anterior_id) references experiencias (usuario_id, id)
        on delete set null (anterior_id)
);
create index experiencias_tempo on experiencias (usuario_id, ocorrida_em desc);
create index experiencias_projetos on experiencias using gin (projetos);

-- ---------------- documentos e conhecimento ----------------
create table documentos (
    id         uuid primary key default gen_random_uuid(),
    usuario_id uuid not null default app_usuario() references usuarios on delete cascade,
    nome       text not null,
    tipo       text not null check (tipo in ('pdf', 'txt', 'md', 'docx', 'csv')),
    sha256     text not null,
    estado     text not null default 'pendente' check (estado in ('pendente', 'processado', 'erro')),
    criado_em  timestamptz not null default now(),
    unique (usuario_id, id),
    unique (usuario_id, sha256)
);

create table trechos (
    id           uuid primary key default gen_random_uuid(),
    usuario_id   uuid not null default app_usuario() references usuarios on delete cascade,
    documento_id uuid not null,
    ordem        int not null,
    conteudo     text not null,
    unique (usuario_id, id),
    unique (usuario_id, documento_id, ordem),
    foreign key (usuario_id, documento_id) references documentos (usuario_id, id) on delete cascade
);

create table conhecimentos (
    id            uuid primary key default gen_random_uuid(),
    usuario_id    uuid not null default app_usuario() references usuarios on delete cascade,
    titulo        text not null,
    conteudo      text not null check (btrim(conteudo) <> ''),
    chave         text generated always as
                  (md5(lower(regexp_replace(btrim(conteudo), '\s+', ' ', 'g')))) stored,
    categoria     text not null,
    fonte         text not null,
    documento_id  uuid,
    estado        text not null default 'ativa'
                  check (estado in ('ativa', 'desatualizada', 'arquivada')),
    criada_em     timestamptz not null default now(),
    atualizada_em timestamptz not null default now(),
    unique (usuario_id, id),
    unique (usuario_id, categoria, titulo, chave),
    foreign key (usuario_id, documento_id) references documentos (usuario_id, id) on delete cascade
);

create table conceitos (
    id         uuid primary key default gen_random_uuid(),
    usuario_id uuid not null default app_usuario() references usuarios on delete cascade,
    nome       text not null,
    descricao  text,
    unique (usuario_id, id)
);
create unique index conceitos_nome_uk on conceitos (usuario_id, lower(nome));

create table conceito_relacoes (
    usuario_id uuid not null default app_usuario() references usuarios on delete cascade,
    de_id      uuid not null,
    para_id    uuid not null,
    tipo       text not null default 'relacionado',
    primary key (usuario_id, de_id, para_id, tipo),
    foreign key (usuario_id, de_id) references conceitos (usuario_id, id) on delete cascade,
    foreign key (usuario_id, para_id) references conceitos (usuario_id, id) on delete cascade
);

create table conhecimento_conceitos (
    usuario_id      uuid not null default app_usuario() references usuarios on delete cascade,
    conhecimento_id uuid not null,
    conceito_id     uuid not null,
    primary key (usuario_id, conhecimento_id, conceito_id),
    foreign key (usuario_id, conhecimento_id) references conhecimentos (usuario_id, id) on delete cascade,
    foreign key (usuario_id, conceito_id) references conceitos (usuario_id, id) on delete cascade
);

-- ---------------- embeddings ----------------
-- 1024 dimensões (padrão dos modelos da Voyage). Outro tamanho pede nova migração.
create table embeddings (
    id              uuid primary key default gen_random_uuid(),
    usuario_id      uuid not null default app_usuario() references usuarios on delete cascade,
    memoria_id      uuid,
    conhecimento_id uuid,
    experiencia_id  uuid,
    trecho_id       uuid,
    modelo          text not null,
    vetor           vector(1024) not null,
    criado_em       timestamptz not null default now(),
    check (num_nonnulls(memoria_id, conhecimento_id, experiencia_id, trecho_id) = 1),
    foreign key (usuario_id, memoria_id) references memorias (usuario_id, id) on delete cascade,
    foreign key (usuario_id, conhecimento_id) references conhecimentos (usuario_id, id) on delete cascade,
    foreign key (usuario_id, experiencia_id) references experiencias (usuario_id, id) on delete cascade,
    foreign key (usuario_id, trecho_id) references trechos (usuario_id, id) on delete cascade
);
create index embeddings_dono on embeddings (usuario_id, modelo);
create index embeddings_vetor on embeddings using hnsw (vetor vector_cosine_ops);

-- ---------------- aprendizado e reflexão ----------------
create table correcoes (
    id                uuid primary key default gen_random_uuid(),
    usuario_id        uuid not null default app_usuario() references usuarios on delete cascade,
    memoria_antiga_id uuid,
    memoria_nova_id   uuid,
    justificativa     text,
    estado            text not null default 'pendente'
                      check (estado in ('pendente', 'aplicada', 'rejeitada')),
    criada_em         timestamptz not null default now(),
    foreign key (usuario_id, memoria_antiga_id) references memorias (usuario_id, id)
        on delete set null (memoria_antiga_id),
    foreign key (usuario_id, memoria_nova_id) references memorias (usuario_id, id)
        on delete set null (memoria_nova_id)
);

create table preferencias (
    id            uuid primary key default gen_random_uuid(),
    usuario_id    uuid not null default app_usuario() references usuarios on delete cascade,
    chave         text not null,
    valor         text not null,
    origem        text not null,
    confianca     real not null default 0.5 check (confianca between 0 and 1),
    atualizada_em timestamptz not null default now(),
    unique (usuario_id, chave)
);

create table reflexoes (
    id          uuid primary key default gen_random_uuid(),
    usuario_id  uuid not null default app_usuario() references usuarios on delete cascade,
    conversa_id uuid,
    conteudo    text not null,
    origem      text not null,
    criada_em   timestamptz not null default now(),
    foreign key (usuario_id, conversa_id) references conversas (usuario_id, id)
        on delete set null (conversa_id)
);
create unique index reflexoes_sem_duplicata on reflexoes (usuario_id, origem, md5(conteudo));
create unique index experiencias_sem_duplicata
    on experiencias (usuario_id, origem, ocorrida_em, md5(resumo));

-- ---------------- histórico de alterações ----------------
create table historico (
    id          bigint generated always as identity primary key,
    usuario_id  uuid not null references usuarios on delete cascade,
    tabela      text not null,
    registro_id uuid not null,
    acao        text not null check (acao in ('criada', 'alterada', 'apagada')),
    antes       jsonb,
    depois      jsonb,
    criado_em   timestamptz not null default now()
);
create index historico_registro on historico (usuario_id, registro_id, id);

-- security definer: o app lê o histórico, mas não consegue escrever nem adulterar.
create function registrar_historico() returns trigger
language plpgsql security definer set search_path = public as $$
begin
    if tg_op = 'INSERT' then
        insert into historico (usuario_id, tabela, registro_id, acao, depois)
        values (new.usuario_id, tg_table_name, new.id, 'criada', to_jsonb(new));
    elsif tg_op = 'UPDATE' then
        insert into historico (usuario_id, tabela, registro_id, acao, antes, depois)
        values (new.usuario_id, tg_table_name, new.id, 'alterada', to_jsonb(old), to_jsonb(new));
    else
        -- apagar de verdade: o conteúdo some também do histórico
        delete from historico where usuario_id = old.usuario_id and registro_id = old.id;
        if exists (select 1 from usuarios where id = old.usuario_id) then
            insert into historico (usuario_id, tabela, registro_id, acao)
            values (old.usuario_id, tg_table_name, old.id, 'apagada');
        end if;
    end if;
    return null;
end $$;

do $$
declare t text;
begin
    foreach t in array array['memorias', 'conhecimentos', 'preferencias'] loop
        execute format('create trigger %I before update on %I for each row
                        execute function marcar_atualizacao()', t || '_data', t);
        execute format('create trigger %I after insert or update or delete on %I for each row
                        execute function registrar_historico()', t || '_historico', t);
    end loop;

    -- isolamento entre usuários
    foreach t in array array[
        'sessoes', 'conversas', 'mensagens', 'memorias', 'memoria_relacoes', 'experiencias',
        'documentos', 'trechos', 'conhecimentos', 'conceitos', 'conceito_relacoes',
        'conhecimento_conceitos', 'embeddings', 'correcoes', 'preferencias', 'reflexoes',
        'historico'
    ] loop
        execute format('alter table %I enable row level security', t);
        execute format('create policy dono on %I using (usuario_id = app_usuario())
                        with check (usuario_id = app_usuario())', t);
        if t = 'historico' then
            execute format('grant select on %I to tanya_app', t);
        else
            execute format('grant select, insert, update, delete on %I to tanya_app', t);
        end if;
    end loop;
end $$;

grant usage on schema public to tanya_app;
