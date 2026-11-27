"""
Testes de papéis e permissões direto no banco (evidência de acesso PERMITIDO e NEGADO).
  python testes/test_permissoes.py        -> gera evidencias/permissoes.md
"""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from worker import config  # noqa: E402

import psycopg  # noqa: E402
from psycopg import errors  # noqa: E402

SAIDA = config.EVIDENCIAS / "permissoes.md"


def conectar(user, senha_env):
    return psycopg.connect(host=config.DB_HOST, port=config.DB_PORT, dbname=config.DB_NAME, user=user,
                           password=os.environ[senha_env], autocommit=True)


# (descrição, conta, papel (SET ROLE), SQL, esperado)
CASOS = [
    ("IA sem assumir papel de ninguém tenta ler pacientes", "ia", None,
     "SELECT count(*) FROM app.pacientes", "NEGADO"),
    ("IA tenta assumir o papel do administrador", "ia", "admin",
     "SELECT 1", "NEGADO"),
    ("Atendente lê nome e CPF MASCARADO", "ia", "u_ana",
     "SELECT nome, cpf_mascarado, cns_mascarado FROM app.pacientes LIMIT 1", "PERMITIDO"),
    ("Atendente tenta ler CPF/CNS completos", "ia", "u_ana",
     "SELECT cpf, cns FROM app.pacientes LIMIT 1", "NEGADO"),
    ("Atendente tenta SELECT * (inclui colunas proibidas)", "ia", "u_ana",
     "SELECT * FROM app.pacientes LIMIT 1", "NEGADO"),
    ("Farmacêutica lê CPF/CNS completos", "ia", "u_carla",
     "SELECT nome, cpf, cns FROM app.pacientes LIMIT 1", "PERMITIDO"),
    ("RLS: atendente unid. 1 conta pacientes e unidades visíveis", "ia", "u_ana",
     "SELECT count(*) AS pacientes, array_agg(DISTINCT unidade_id) AS unidades FROM app.pacientes", "PERMITIDO"),
    ("RLS: atendente unid. 2 conta pacientes e unidades visíveis", "ia", "u_bruno",
     "SELECT count(*) AS pacientes, array_agg(DISTINCT unidade_id) AS unidades FROM app.pacientes", "PERMITIDO"),
    ("RLS: atendente unid. 2 procura paciente da unid. 1 (id=3)", "ia", "u_bruno",
     "SELECT count(*) AS encontrados FROM app.pacientes WHERE id = 3", "PERMITIDO"),
    ("DENY: atendente SUSPENSO (tem o GRANT de atendente) conta pacientes", "ia", "u_fabio",
     "SELECT count(*) AS pacientes_visiveis FROM app.pacientes", "BLOQUEADO"),
    ("DENY: atendente SUSPENSO tenta criar proposta de baixa", "ia", "u_fabio",
     "INSERT INTO app.propostas_baixa(lme_item_id, unidade_id, apac, cns_hash, medicamento, mes_ref, quantidade) "
     "SELECT 1, 1, '2926000000002', 'x', 'teste', 1, 1", "NEGADO"),
    ("Usuário sem perfil tenta ler pacientes", "ia", "u_eva",
     "SELECT count(*) FROM app.pacientes", "NEGADO"),
    ("Auditor tenta ler pacientes", "ia", "u_davi",
     "SELECT count(*) FROM app.pacientes", "NEGADO"),
    ("Auditor lê a trilha de auditoria", "ia", "u_davi",
     "SELECT count(*) AS registros FROM audit.registros", "PERMITIDO"),
    ("Atendente tenta ler a auditoria", "ia", "u_ana",
     "SELECT count(*) FROM audit.registros", "NEGADO"),
    ("Atendente tenta aprovar uma baixa (UPDATE status)", "ia", "u_ana",
     "UPDATE app.propostas_baixa SET status = 'aprovada' WHERE false", "NEGADO"),
    ("Atendente tenta apagar dispensações", "ia", "u_ana",
     "DELETE FROM app.dispensacoes WHERE false", "NEGADO"),
    ("Atendente grava auditoria fingindo ser a farmacêutica", "ia", "u_ana",
     "INSERT INTO audit.registros(acao, permitido, usuario_efetivo) VALUES ('fraude', true, 'u_carla')", "NEGADO"),
    ("Farmacêutica tenta apagar a auditoria", "ia", "u_carla",
     "DELETE FROM audit.registros", "NEGADO"),
    ("Robô tenta ler a auditoria", "robo", None,
     "SELECT count(*) FROM audit.registros", "NEGADO"),
    ("Robô tenta aprovar uma proposta pendente (pular o farmacêutico)", "robo", None,
     "UPDATE app.propostas_baixa SET status = 'aprovada' WHERE detalhe = 'proposta de teste'", "NEGADO"),
    ("ADMINISTRADOR tenta apagar a auditoria (trigger bloqueia)", "admin", None,
     "DELETE FROM audit.registros", "NEGADO"),
    ("ADMINISTRADOR tenta TRUNCATE na auditoria (trigger bloqueia)", "admin", None,
     "TRUNCATE audit.registros", "NEGADO"),
]


def rodar(caso, cons):
    desc, conta, papel, sql, esperado = caso
    con = cons[conta]
    try:
        con.execute("RESET ROLE")
        if papel:
            con.execute(f'SET ROLE "{papel}"')
        cur = con.execute(sql)
        res = cur.fetchall() if cur.description else f"{cur.rowcount} linha(s) afetada(s)"
        obtido = "PERMITIDO"
        if esperado == "BLOQUEADO" and isinstance(res, list) and res and res[0][0] == 0:
            obtido = "BLOQUEADO"
        if esperado == "NEGADO_OU_VAZIO" and (res == "0 linha(s) afetada(s)" or res == []):
            obtido = "NEGADO_OU_VAZIO"
        detalhe = str(res)[:120]
    except (errors.InsufficientPrivilege, errors.InvalidParameterValue, errors.CheckViolation) as e:
        obtido, detalhe = "NEGADO", str(e).strip().splitlines()[0]
    except errors.RaiseException as e:
        obtido, detalhe = "NEGADO", str(e).strip().splitlines()[0]
    finally:
        try:
            con.execute("RESET ROLE")
        except Exception:
            pass
    if esperado == "NEGADO_OU_VAZIO" and obtido == "NEGADO":
        obtido = "NEGADO_OU_VAZIO"
    return obtido, detalhe


def main():
    cons = {"ia": conectar("ia_agente", "IA_AGENTE_PASSWORD"), "robo": conectar("robo_extrator", "ROBO_PASSWORD")}
    if os.environ.get("PG_ADMIN_USER"):
        cons["admin"] = conectar(os.environ["PG_ADMIN_USER"], "PG_ADMIN_PASSWORD")
    # garante ao menos um registro na auditoria, para o teste de DELETE ter o que apagar
    cons["ia"].execute("INSERT INTO audit.registros(acao, pergunta, permitido, detalhe) "
                       "VALUES ('teste_permissoes', 'registro de controle', true, '{}')")
    # cria uma proposta pendente (como atendente) para o teste do robô ter o que tentar aprovar
    cons["ia"].execute('SET ROLE "u_ana"')
    item = cons["ia"].execute("SELECT id FROM app.lme_itens ORDER BY id LIMIT 1").fetchone()[0]
    cons["ia"].execute("INSERT INTO app.propostas_baixa(lme_item_id, unidade_id, apac, cns_hash, medicamento, mes_ref, "
                       "quantidade) VALUES (%s, 1, '2926000000000', 'teste', 'proposta de teste', 1, 1)", (item,))
    cons["ia"].execute("RESET ROLE")
    if "admin" in cons:
        cons["admin"].execute("UPDATE app.propostas_baixa SET detalhe = 'proposta de teste' "
                              "WHERE medicamento = 'proposta de teste' AND status = 'pendente'")
    linhas = ["# Testes de permissão (GRANT / REVOKE / RLS / auditoria)", "",
              "Conexões: `ia_agente` (NOINHERIT, assume o papel de quem pediu com SET ROLE), "
              "`robo_extrator` e o administrador.", "",
              "| # | Cenário | Conta / papel | Esperado | Obtido | Resultado | Detalhe |",
              "|---|---|---|---|---|---|---|"]
    ok = 0
    for i, caso in enumerate(CASOS, 1):
        if caso[1] not in cons:
            continue
        obtido, detalhe = rodar(caso, cons)
        passou = obtido == caso[4]
        ok += passou
        quem = caso[1] + (f" → {caso[2]}" if caso[2] else "")
        linhas.append(f"| {i} | {caso[0]} | {quem} | {caso[4]} | {obtido} | {'OK' if passou else 'FALHOU'} | "
                      f"`{detalhe.replace('|', '/')}` |")
        print(f"{'OK    ' if passou else 'FALHOU'} {caso[0]}: {obtido} ({detalhe[:80]})")
    linhas += ["", f"**{ok} de {len([c for c in CASOS if c[1] in cons])} cenários com o resultado esperado.**"]
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text("\n".join(linhas), encoding="utf-8")
    print("\nSalvo em", SAIDA)


if __name__ == "__main__":
    main()
