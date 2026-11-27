-- =====================================================================
-- 30_rls_regras.sql  -  Row Level Security + regras de negócio no banco
-- =====================================================================

-- ---------- RLS: cada usuário só enxerga as linhas da PRÓPRIA unidade ----------
-- (SELECT app.unidade_de(current_user)) é avaliado uma vez por consulta.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pacientes','lmes','lme_itens','dispensacoes','propostas_baixa'] LOOP
    EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY por_unidade ON app.%I
                     USING (unidade_id = (SELECT app.unidade_de(current_user)))
                     WITH CHECK (unidade_id = (SELECT app.unidade_de(current_user)))$p$, t);
  END LOOP;
END $$;

-- ---------- DENY: usuário suspenso ----------
-- No PostgreSQL não há DENY. Uma política RESTRITIVA faz esse papel: ela é
-- combinada com AND às demais, então vence qualquer GRANT ou política permissiva.
-- Cenário: atendente afastado/desligado continua com o papel de atendente
-- (por esquecimento ou até o RH concluir), mas não pode ver nem gravar nada.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pacientes','lmes','lme_itens','dispensacoes','propostas_baixa'] LOOP
    EXECUTE format($p$CREATE POLICY nega_suspenso ON app.%I AS RESTRICTIVE
                     USING (NOT pg_has_role(current_user, 'grp_suspenso', 'MEMBER'))
                     WITH CHECK (NOT pg_has_role(current_user, 'grp_suspenso', 'MEMBER'))$p$, t);
  END LOOP;
END $$;

-- A base de conhecimento (RAG) não tem dado de paciente: todos com acesso leem tudo.
ALTER TABLE app.rag_chunks ENABLE ROW LEVEL SECURITY;
CREATE POLICY leitura_livre ON app.rag_chunks FOR SELECT USING (true);
CREATE POLICY carga ON app.rag_chunks FOR ALL TO rag_carga USING (true) WITH CHECK (true);

-- ---------- Propostas de baixa: fluxo controlado pelo banco ----------
--   pendente  -> aprovada | rejeitada   (só farmacêutico, e não pode ser quem propôs)
--   aprovada  -> executada | erro       (só o robô)
CREATE FUNCTION app.trg_propostas_fluxo() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE v_perfil text := app.perfil_de(current_user);
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.status       := 'pendente';
    NEW.proposto_por := current_user;
    NEW.proposto_em  := now();
    NEW.decidido_por := NULL; NEW.decidido_em := NULL; NEW.executado_em := NULL;
    RETURN NEW;
  END IF;

  IF NEW.status = OLD.status THEN
    RETURN NEW;
  END IF;

  IF OLD.status = 'pendente' AND NEW.status IN ('aprovada','rejeitada') THEN
    IF v_perfil <> 'farmaceutico' THEN
      RAISE EXCEPTION 'Somente farmacêutico pode aprovar/rejeitar baixa (perfil atual: %)', v_perfil
        USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF current_user = OLD.proposto_por THEN
      RAISE EXCEPTION 'Segregação de funções: quem propôs a baixa não pode aprová-la'
        USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.decidido_por := current_user;
    NEW.decidido_em  := now();
    RETURN NEW;
  END IF;

  IF OLD.status = 'aprovada' AND NEW.status IN ('executada','erro') THEN
    IF v_perfil <> 'servico' THEN
      RAISE EXCEPTION 'Somente o robô executa baixa aprovada' USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.executado_em := now();
    RETURN NEW;
  END IF;

  RAISE EXCEPTION 'Transição de status inválida: % -> %', OLD.status, NEW.status
    USING ERRCODE = 'check_violation';
END $$;

CREATE TRIGGER propostas_fluxo
BEFORE INSERT OR UPDATE ON app.propostas_baixa
FOR EACH ROW EXECUTE FUNCTION app.trg_propostas_fluxo();

-- ---------- Auditoria somente-inserção ----------
CREATE FUNCTION audit.trg_carimbo() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.quando          := clock_timestamp();
  NEW.usuario_sessao  := session_user;   -- conta que conectou (ex.: ia_agente)
  NEW.usuario_efetivo := current_user;   -- em nome de quem (ex.: u_ana)
  RETURN NEW;
END $$;

CREATE FUNCTION audit.trg_bloqueia() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Auditoria é somente-inserção: % bloqueado', TG_OP
    USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER carimbo BEFORE INSERT ON audit.registros
FOR EACH ROW EXECUTE FUNCTION audit.trg_carimbo();
CREATE TRIGGER bloqueia_alteracao BEFORE UPDATE OR DELETE ON audit.registros
FOR EACH ROW EXECUTE FUNCTION audit.trg_bloqueia();
CREATE TRIGGER bloqueia_truncate BEFORE TRUNCATE ON audit.registros
FOR EACH STATEMENT EXECUTE FUNCTION audit.trg_bloqueia();
