-- =====================================================================
-- 20_perfis.sql  -  Papéis (roles), usuários e permissões (GRANT / REVOKE)
-- No PostgreSQL não existe DENY: o equivalente é o REVOKE explícito.
-- Tudo que não foi concedido (GRANT) é negado por padrão.
-- Senhas chegam por variável (-v) a partir do .env, nunca ficam no código.
-- =====================================================================

-- Fechar o banco para quem não foi autorizado
REVOKE ALL ON DATABASE farmacia FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;  -- schema public só guarda a extensão pgvector

-- ---------- Grupos (perfis) - não fazem login ----------
CREATE ROLE grp_atendente    NOLOGIN;
CREATE ROLE grp_farmaceutico NOLOGIN;
CREATE ROLE grp_auditor      NOLOGIN;
-- grp_suspenso funciona como DENY: quem está nele não vê nenhuma linha,
-- mesmo tendo GRANT por outro grupo (políticas RLS restritivas, ver 30_rls_regras.sql)
CREATE ROLE grp_suspenso     NOLOGIN;

-- ---------- Usuários de demonstração (fictícios) ----------
-- NOLOGIN: ninguém conecta direto como eles; a IA "veste" o papel
-- do usuário que fez o pedido (SET ROLE) e fica limitada a ele.
CREATE ROLE u_ana   NOLOGIN IN ROLE grp_atendente;     -- atendente, unidade 1
CREATE ROLE u_bruno NOLOGIN IN ROLE grp_atendente;     -- atendente, unidade 2
CREATE ROLE u_carla NOLOGIN IN ROLE grp_farmaceutico;  -- farmacêutica, unidade 1
CREATE ROLE u_davi  NOLOGIN IN ROLE grp_auditor;       -- auditor
CREATE ROLE u_eva   NOLOGIN;                           -- sem nenhum perfil
CREATE ROLE u_fabio NOLOGIN IN ROLE grp_atendente, grp_suspenso;  -- atendente suspenso (DENY)

-- ---------- Contas de serviço (fazem login) ----------
-- ia_agente: NOINHERIT => sozinho não enxerga NADA. Só ganha acesso
-- depois de SET ROLE para o usuário que pediu.
CREATE ROLE ia_agente     LOGIN NOINHERIT PASSWORD :'ia_pw';
CREATE ROLE robo_extrator LOGIN PASSWORD :'robo_pw';
CREATE ROLE rag_carga     LOGIN PASSWORD :'rag_pw';

GRANT u_ana, u_bruno, u_carla, u_davi, u_eva, u_fabio TO ia_agente;
GRANT CONNECT ON DATABASE farmacia TO ia_agente, robo_extrator, rag_carga;

-- ---------- Cadastros básicos ----------
INSERT INTO app.unidades VALUES
  (1, 'Farmácia Regional A (fictícia)', '9000001'),
  (2, 'Farmácia Regional B (fictícia)', '9000002'),
  (3, 'Farmácia Regional C (fictícia)', '9000003');

INSERT INTO app.usuarios (login, nome, perfil, unidade_id) VALUES
  ('u_ana',         'Ana Atendente',       'atendente',    1),
  ('u_bruno',       'Bruno Atendente',     'atendente',    2),
  ('u_carla',       'Carla Farmacêutica',  'farmaceutico', 1),
  ('u_davi',        'Davi Auditor',        'auditor',      NULL),
  ('u_eva',         'Eva Sem Perfil',      'sem_acesso',   NULL),
  ('u_fabio',       'Fabio Suspenso',      'atendente',    1),
  ('robo_extrator', 'Robô extrator',       'servico',      1);

-- ---------- Funções auxiliares ----------
-- SECURITY DEFINER: leem app.usuarios sem dar SELECT nessa tabela a ninguém.
CREATE FUNCTION app.unidade_de(p_login name) RETURNS smallint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, pg_temp AS
$$ SELECT unidade_id FROM app.usuarios WHERE login = p_login $$;

CREATE FUNCTION app.perfil_de(p_login name) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, pg_temp AS
$$ SELECT coalesce((SELECT perfil FROM app.usuarios WHERE login = p_login), 'sem_acesso') $$;

REVOKE ALL ON FUNCTION app.unidade_de(name), app.perfil_de(name) FROM PUBLIC;

-- Autenticação: o worker só assume o papel de um usuário depois de conferir
-- o token dele. Compara o hash; o token nunca é gravado.
CREATE FUNCTION auth.autenticar(p_login name, p_token text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, pg_temp AS
$$ SELECT coalesce((SELECT token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex')
                    FROM app.usuarios WHERE login = p_login AND token_hash IS NOT NULL), false) $$;
REVOKE ALL ON FUNCTION auth.autenticar(name, text) FROM PUBLIC;
GRANT USAGE ON SCHEMA auth TO ia_agente;
GRANT EXECUTE ON FUNCTION auth.autenticar(name, text) TO ia_agente;

-- =====================================================================
-- GRANTS
-- =====================================================================
GRANT USAGE ON SCHEMA app   TO grp_atendente, grp_farmaceutico, robo_extrator, rag_carga;
GRANT USAGE ON SCHEMA audit TO grp_atendente, grp_farmaceutico, grp_auditor, robo_extrator, u_eva, ia_agente;
GRANT EXECUTE ON FUNCTION app.unidade_de(name), app.perfil_de(name)
      TO grp_atendente, grp_farmaceutico, grp_auditor, robo_extrator, u_eva, ia_agente;

-- ---- Atendente: vê CPF/CNS só MASCARADOS (GRANT por coluna) ----
GRANT SELECT (id, nome, cpf_mascarado, cns_mascarado, cpf_hash, cns_hash, data_nasc, unidade_id, atualizado_em)
      ON app.pacientes TO grp_atendente;
GRANT SELECT ON app.lmes, app.lme_itens, app.medicamentos, app.dispensacoes TO grp_atendente;
GRANT SELECT ON app.propostas_baixa TO grp_atendente;
GRANT INSERT (lme_item_id, unidade_id, apac, cns_hash, medicamento, mes_ref, quantidade)
      ON app.propostas_baixa TO grp_atendente;
GRANT USAGE ON SEQUENCE app.propostas_baixa_id_seq TO grp_atendente;
GRANT SELECT (id, fonte, titulo, trecho, embedding, tsv) ON app.rag_chunks TO grp_atendente;

-- ---- Farmacêutico: vê tudo do paciente e é o ÚNICO que aprova baixa ----
GRANT SELECT ON app.pacientes, app.lmes, app.lme_itens, app.medicamentos, app.dispensacoes
      TO grp_farmaceutico;
GRANT SELECT ON app.propostas_baixa TO grp_farmaceutico;
GRANT INSERT (lme_item_id, unidade_id, apac, cns_hash, medicamento, mes_ref, quantidade)
      ON app.propostas_baixa TO grp_farmaceutico;
GRANT UPDATE (status) ON app.propostas_baixa TO grp_farmaceutico;
GRANT USAGE ON SEQUENCE app.propostas_baixa_id_seq TO grp_farmaceutico;
GRANT SELECT (id, fonte, titulo, trecho, embedding, tsv) ON app.rag_chunks TO grp_farmaceutico;

-- ---- Auditor: só a trilha de auditoria ----
GRANT SELECT ON audit.registros TO grp_auditor;

-- ---- Robô extrator: grava o que extraiu e executa baixas APROVADAS ----
GRANT SELECT, INSERT, UPDATE ON app.pacientes, app.lmes, app.lme_itens TO robo_extrator;
GRANT SELECT, INSERT ON app.medicamentos, app.dispensacoes TO robo_extrator;
GRANT SELECT ON app.propostas_baixa TO robo_extrator;
GRANT UPDATE (status, executado_em, detalhe) ON app.propostas_baixa TO robo_extrator;
GRANT USAGE ON SEQUENCE app.pacientes_id_seq, app.lmes_id_seq, app.lme_itens_id_seq,
      app.medicamentos_id_seq, app.dispensacoes_id_seq TO robo_extrator;

-- ---- Carga do RAG ----
GRANT SELECT, INSERT, DELETE ON app.rag_chunks TO rag_carga;
GRANT USAGE ON SEQUENCE app.rag_chunks_id_seq TO rag_carga;

-- ---- Auditoria: todos podem INSERIR (só algumas colunas), ninguém altera ----
-- usuario_sessao / usuario_efetivo / quando NÃO estão no GRANT: são
-- preenchidos pelo banco (trigger), então ninguém assina por outra pessoa.
GRANT INSERT (acao, pergunta, permitido, linhas, detalhe) ON audit.registros
      TO grp_atendente, grp_farmaceutico, grp_auditor, robo_extrator, u_eva, ia_agente;
GRANT USAGE ON SEQUENCE audit.registros_id_seq
      TO grp_atendente, grp_farmaceutico, grp_auditor, robo_extrator, u_eva, ia_agente;

-- =====================================================================
-- "DENY" explícito (REVOKE) - documenta o que é PROIBIDO
-- =====================================================================
REVOKE SELECT (cpf, cns, nome_mae) ON app.pacientes FROM grp_atendente;  -- documento completo
REVOKE UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA app
       FROM grp_atendente, grp_auditor;
REVOKE DELETE, TRUNCATE ON ALL TABLES IN SCHEMA app FROM grp_farmaceutico, robo_extrator;
REVOKE UPDATE, DELETE, TRUNCATE ON audit.registros FROM PUBLIC;
REVOKE ALL ON app.usuarios FROM PUBLIC;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;
