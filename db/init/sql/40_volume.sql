-- =====================================================================
-- 40_volume.sql  -  Carga histórica SINTÉTICA (100% fictícia) para volume
--   ~200 mil pacientes, ~400 mil LMEs, ~400 mil itens, ~900 mil dispensações
-- CPFs/CNS gerados por fórmula, sem relação com pessoas reais.
-- =====================================================================
SELECT setseed(0.42);

INSERT INTO app.medicamentos (codigo, descricao) VALUES
 ('0604380011','RISPERIDONA 1,0 MG/ML SOLUÇÃO ORAL (POR FRASCO DE 30 ML)'),
 ('0604380020','RISPERIDONA 2 MG (POR COMPRIMIDO)'),
 ('0604360019','OLANZAPINA 10 MG (POR COMPRIMIDO)'),
 ('0604370015','QUETIAPINA 25 MG (POR COMPRIMIDO)'),
 ('0604340018','CLOZAPINA 100 MG (POR COMPRIMIDO)'),
 ('0604690010','LEVETIRACETAM 250 MG (POR COMPRIMIDO)'),
 ('0604320017','ADALIMUMABE 40 MG INJETÁVEL (POR SERINGA)'),
 ('0604530012','METOTREXATO 2,5 MG (POR COMPRIMIDO)'),
 ('0604490018','MICOFENOLATO DE MOFETILA 500 MG (POR COMPRIMIDO)'),
 ('0604500014','TACROLIMO 1 MG (POR CÁPSULA)'),
 ('0604270019','DONEPEZILA 10 MG (POR COMPRIMIDO)'),
 ('0604280015','RIVASTIGMINA 9 MG ADESIVO TRANSDÉRMICO'),
 ('0604580010','SEVELAMER 800 MG (POR COMPRIMIDO)'),
 ('0604210016','FORMOTEROL + BUDESONIDA 12/400 MCG (POR CÁPSULA)'),
 ('0604600016','ALFAEPOETINA 4.000 UI INJETÁVEL (POR FRASCO-AMPOLA)');

-- ---------- Pacientes ----------
INSERT INTO app.pacientes (nome, cpf, cns, data_nasc, nome_mae, unidade_id)
SELECT
  n.pn[1 + floor(random()*array_length(n.pn,1))::int] || ' ' ||
  n.sn[1 + floor(random()*array_length(n.sn,1))::int] || ' ' ||
  n.sn[1 + floor(random()*array_length(n.sn,1))::int],
  lpad((10000000000 + i::bigint*7919)::text, 11, '0'),
  (700000000000000 + i::bigint*104729)::text,
  date '1940-01-01' + floor(random()*30000)::int,
  n.mn[1 + floor(random()*array_length(n.mn,1))::int] || ' ' ||
  n.sn[1 + floor(random()*array_length(n.sn,1))::int] || ' ' ||
  n.sn[1 + floor(random()*array_length(n.sn,1))::int],
  1 + (i % 3)
FROM generate_series(1, 200000) AS i,
LATERAL (SELECT
  ARRAY['JOSE','MARIA','ANA','JOAO','ANTONIO','FRANCISCA','CARLOS','PAULO','LUCAS','JULIANA',
        'PEDRO','ADRIANA','MARCOS','RAFAEL','LUIZA','GABRIEL','BEATRIZ','MATEUS','LARISSA','IGOR',
        'RENATA','TIAGO','CAMILA','DIEGO','PATRICIA','VITOR','SABRINA','HUGO','TATIANE','CAIO'] AS pn,
  ARRAY['MARIA','ANA','JOSEFA','RITA','LUCIA','TEREZA','RAIMUNDA','CLARA','SONIA','VERA',
        'HELENA','IRENE','MARTA','EDNA','NILZA'] AS mn,
  ARRAY['SILVA','SANTOS','OLIVEIRA','SOUZA','LIMA','PEREIRA','COSTA','RODRIGUES','ALMEIDA','NASCIMENTO',
        'CARVALHO','ARAUJO','RIBEIRO','BARBOSA','ROCHA','DIAS','MOREIRA','CARDOSO','TEIXEIRA','MENDES',
        'FREITAS','CAVALCANTI','MONTEIRO','REIS','PINTO','CORREIA','FERRAZ','BRITO','VIEIRA','MACEDO'] AS sn
  WHERE i > 0) AS n;

-- ---------- LMEs: 1 vigente (k=0) + 1 anterior encerrada (k=1) por paciente ----------
INSERT INTO app.lmes (paciente_id, apac, cid, unidade_id, vig_inicio, vig_fim, versao, status)
SELECT p.id,
       (2926000000000 + p.id*2 + k)::text,
       (ARRAY['F840','F200','F209','F311','G309','G400','M058','M069','N180','J450','L400','E230'])
         [1 + floor(random()*12)::int],
       p.unidade_id,
       x.ini,
       (x.ini + interval '3 months' - interval '1 day')::date,
       CASE WHEN k = 0 THEN '1/' ELSE '2/' END || (4 + floor(random()*3))::int || '.0',
       CASE WHEN k = 1 THEN 'LME Encerrado'
            ELSE (ARRAY['Em Dispensação','Em Dispensação','Em Dispensação','Em Dispensação',
                        'Em Dispensação','Em Dispensação','Em Dispensação',
                        'Aguardando Avaliação','Devolvida','Indeferida'])[1 + floor(random()*10)::int]
       END
FROM app.pacientes p
CROSS JOIN generate_series(0, 1) AS k
CROSS JOIN LATERAL (
  SELECT date_trunc('month', current_date
         - ((k*3 + floor(random()*3))::int + 0*p.id) * interval '1 month')::date AS ini
) AS x;

-- ---------- Itens (1 medicamento por LME) ----------
INSERT INTO app.lme_itens (lme_id, medicamento_id, unidade_id, qtd_mes1, qtd_mes2, qtd_mes3)
SELECT l.id, 1 + floor(random()*15)::int, l.unidade_id, q.q, q.q, q.q
FROM app.lmes l
CROSS JOIN LATERAL (SELECT (1 + floor(random()*6))::int + 0*l.id AS q) AS q;

-- ---------- Dispensações: meses já decorridos, ~85% dispensados ----------
INSERT INTO app.dispensacoes (lme_item_id, unidade_id, mes_ref, quantidade, dispensado_em, dispensado_por)
SELECT i.id, i.unidade_id, m,
       CASE m WHEN 1 THEN i.qtd_mes1 WHEN 2 THEN i.qtd_mes2 ELSE i.qtd_mes3 END,
       (l.vig_inicio + (m-1) * interval '1 month' + floor(random()*20)::int * interval '1 day'
        + interval '9 hours'),
       'carga_historica'
FROM app.lme_itens i
JOIN app.lmes l ON l.id = i.lme_id
CROSS JOIN generate_series(1, 3) AS m
WHERE l.status IN ('Em Dispensação','LME Encerrado')
  AND l.vig_inicio + (m-1) * interval '1 month' < date_trunc('month', current_date)
  AND random() < 0.85;

ANALYZE;
