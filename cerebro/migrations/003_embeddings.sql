-- Um vetor por item e por modelo
create unique index embeddings_um_por_modelo on embeddings
    (coalesce(memoria_id, conhecimento_id, experiencia_id, trecho_id), modelo);

-- Se o texto muda, o vetor antigo deixa de valer
create function descartar_vetor() returns trigger language plpgsql as $$
begin
    delete from embeddings
     where coalesce(memoria_id, conhecimento_id, experiencia_id, trecho_id) = new.id;
    return null;
end $$;

create trigger memorias_vetor after update of conteudo on memorias for each row
    when (old.conteudo is distinct from new.conteudo) execute function descartar_vetor();
create trigger conhecimentos_vetor after update of titulo, conteudo on conhecimentos for each row
    when ((old.titulo, old.conteudo) is distinct from (new.titulo, new.conteudo))
    execute function descartar_vetor();
create trigger experiencias_vetor after update of resumo, contexto, resultado on experiencias for each row
    when ((old.resumo, old.contexto, old.resultado) is distinct from (new.resumo, new.contexto, new.resultado))
    execute function descartar_vetor();
create trigger trechos_vetor after update of conteudo on trechos for each row
    when (old.conteudo is distinct from new.conteudo) execute function descartar_vetor();
