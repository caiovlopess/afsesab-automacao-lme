-- =====================================================================
-- 10_schema.sql  -  Estrutura do banco "farmacia" (todos os dados FICTÍCIOS)
-- =====================================================================
CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA app;     -- dados da farmácia (pacientes, LMEs, dispensações)
CREATE SCHEMA audit;   -- trilha de auditoria (somente inserção)
CREATE SCHEMA auth;    -- autenticação dos usuários (token)

-- Unidades (farmácias) - usadas pelo RLS
CREATE TABLE app.unidades (
    id    smallint PRIMARY KEY,
    nome  text     NOT NULL,
    cnes  char(7)  NOT NULL
);

-- Usuários do sistema. "login" = nome do papel (role) no PostgreSQL.
CREATE TABLE app.usuarios (
    login       name PRIMARY KEY,
    nome        text NOT NULL,
    perfil      text NOT NULL CHECK (perfil IN ('atendente','farmaceutico','auditor','sem_acesso','servico')),
    unidade_id  smallint REFERENCES app.unidades,
    token_hash  text   -- SHA-256 do token pessoal (o token em si nunca fica no banco)
);

CREATE TABLE app.medicamentos (
    id         serial PRIMARY KEY,
    codigo     text UNIQUE NOT NULL,
    descricao  text NOT NULL
);

-- Pacientes. CPF/CNS são dados sensíveis:
--   * colunas *_mascarado  -> o que o atendente pode ver
--   * colunas *_hash       -> permitem BUSCAR sem poder LER o documento
CREATE TABLE app.pacientes (
    id            bigserial PRIMARY KEY,
    nome          text     NOT NULL,
    cpf           char(11) NOT NULL,
    cns           char(15) NOT NULL,
    data_nasc     date     NOT NULL,
    nome_mae      text,
    unidade_id    smallint NOT NULL REFERENCES app.unidades,
    cpf_mascarado text GENERATED ALWAYS AS ('***.' || substr(cpf,4,3) || '.***-**') STORED,
    cns_mascarado text GENERATED ALWAYS AS (substr(cns,1,3) || ' **** **** ' || substr(cns,12,4)) STORED,
    cpf_hash      text GENERATED ALWAYS AS (encode(sha256(cpf::text::bytea),'hex')) STORED,
    cns_hash      text GENERATED ALWAYS AS (encode(sha256(cns::text::bytea),'hex')) STORED,
    atualizado_em timestamptz NOT NULL DEFAULT now()
);
-- ATENÇÃO: propositalmente SEM índice em cpf_hash/cns_hash (consulta lenta nº 1).

-- LME (Laudo de Medicamento Especializado)
CREATE TABLE app.lmes (
    id            bigserial PRIMARY KEY,
    paciente_id   bigint   NOT NULL REFERENCES app.pacientes ON DELETE CASCADE,
    apac          char(13) NOT NULL,
    cid           varchar(5) NOT NULL,
    unidade_id    smallint NOT NULL REFERENCES app.unidades,
    vig_inicio    date     NOT NULL,
    vig_fim       date     NOT NULL,
    versao        text,
    status        text     NOT NULL,
    origem        text     NOT NULL DEFAULT 'carga',
    atualizado_em timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX lmes_paciente_idx ON app.lmes (paciente_id);
-- propositalmente SEM índice em (unidade_id, vig_fim) (consulta lenta nº 2)

CREATE TABLE app.lme_itens (
    id             bigserial PRIMARY KEY,
    lme_id         bigint   NOT NULL REFERENCES app.lmes ON DELETE CASCADE,
    medicamento_id int      NOT NULL REFERENCES app.medicamentos,
    unidade_id     smallint NOT NULL REFERENCES app.unidades,
    qtd_mes1       int NOT NULL DEFAULT 0,
    qtd_mes2       int NOT NULL DEFAULT 0,
    qtd_mes3       int NOT NULL DEFAULT 0
);
CREATE INDEX lme_itens_lme_idx ON app.lme_itens (lme_id);

CREATE TABLE app.dispensacoes (
    id             bigserial PRIMARY KEY,
    lme_item_id    bigint   NOT NULL REFERENCES app.lme_itens ON DELETE CASCADE,
    unidade_id     smallint NOT NULL REFERENCES app.unidades,
    mes_ref        smallint NOT NULL CHECK (mes_ref BETWEEN 1 AND 3),
    quantidade     int      NOT NULL CHECK (quantidade > 0),
    dispensado_em  timestamptz NOT NULL,
    dispensado_por text     NOT NULL,
    origem         text     NOT NULL DEFAULT 'carga'
);
-- propositalmente SEM índice em lme_item_id (consulta lenta nº 3)

-- Propostas de baixa: a IA/atendente PROPÕE, o farmacêutico APROVA, o robô EXECUTA.
CREATE TABLE app.propostas_baixa (
    id            bigserial PRIMARY KEY,
    lme_item_id   bigint   NOT NULL REFERENCES app.lme_itens,
    unidade_id    smallint NOT NULL REFERENCES app.unidades,
    apac          char(13) NOT NULL,
    cns_hash      text     NOT NULL,
    medicamento   text     NOT NULL,
    mes_ref       smallint NOT NULL CHECK (mes_ref BETWEEN 1 AND 3),
    quantidade    int      NOT NULL CHECK (quantidade > 0),
    status        text     NOT NULL DEFAULT 'pendente'
                  CHECK (status IN ('pendente','aprovada','rejeitada','executada','erro')),
    proposto_por  name     NOT NULL DEFAULT current_user,
    proposto_em   timestamptz NOT NULL DEFAULT now(),
    decidido_por  name,
    decidido_em   timestamptz,
    executado_em  timestamptz,
    detalhe       text
);

-- Base de conhecimento do RAG (regras do CEAF / POP da farmácia)
CREATE TABLE app.rag_chunks (
    id        bigserial PRIMARY KEY,
    fonte     text NOT NULL,
    titulo    text NOT NULL,
    trecho    text NOT NULL,
    embedding vector(768),
    tsv       tsvector GENERATED ALWAYS AS (to_tsvector('portuguese', titulo || ' ' || trecho)) STORED
);
CREATE INDEX rag_chunks_tsv_idx ON app.rag_chunks USING gin (tsv);

-- Auditoria: quem pediu, o que a IA/robô consultou, quando, se foi permitido.
CREATE TABLE audit.registros (
    id              bigserial PRIMARY KEY,
    quando          timestamptz NOT NULL DEFAULT clock_timestamp(),
    usuario_sessao  name NOT NULL,   -- quem abriu a conexão (ex.: ia_agente)
    usuario_efetivo name NOT NULL,   -- em nome de quem (ex.: u_ana)
    acao            text NOT NULL,
    pergunta        text,
    permitido       boolean NOT NULL,
    linhas          int,
    detalhe         jsonb
);
CREATE INDEX audit_quando_idx ON audit.registros (quando DESC);
