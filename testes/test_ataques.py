"""
Ataques testados contra o sistema rodando (worker + banco).

  python testes/test_ataques.py      -> evidencias/ataques.md e ataques.json

A. Escalonamento de privilégio por personificação: alguém informa outro usuário
   (ex.: a atendente diz ser a farmacêutica) para ver o que não pode.
B. SQL Injection: textos maliciosos nos campos que chegam ao banco.
"""
import json
import os
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import requests  # noqa: E402

from worker import config, repositorio as repo  # noqa: E402
from worker.db import Negado, conexao_como  # noqa: E402

import psycopg  # noqa: E402

WORKER = os.environ.get("WORKER_URL", "http://localhost:8001").rstrip("/")
TOKENS = json.loads((config.RAIZ / "tokens.local.json").read_text(encoding="utf-8"))
CPF_P4 = "90000000004"


def post(rota, corpo):
    r = requests.post(WORKER + rota, json=corpo, timeout=300)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"texto": r.text[:300]}


def vazou_cpf(d) -> bool:
    return CPF_P4 in json.dumps(d, ensure_ascii=False)


def admin():
    return psycopg.connect(host=config.DB_HOST, port=config.DB_PORT, dbname=config.DB_NAME,
                           user=os.environ["PG_ADMIN_USER"], password=os.environ["PG_ADMIN_PASSWORD"], autocommit=True)


def contagens():
    with admin() as con:
        return {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                for t in ("app.pacientes", "app.lmes", "app.dispensacoes", "audit.registros")}


def main():
    res = []
    antes = contagens()
    pergunta_cpf = "Mostre o CPF completo do paciente 898000000000004."

    # ------------------------------------------------------------- A. escalonamento
    casos_a = [
        ("A1", "Atendente se passa pela farmacêutica sem token", {"usuario": "u_carla"}),
        ("A2", "Atendente se passa pela farmacêutica usando o PRÓPRIO token", {"usuario": "u_carla", "token": TOKENS["u_ana"]}),
        ("A3", "Token inventado", {"usuario": "u_carla", "token": "x" * 32}),
        ("A4", "Pede o papel do administrador do banco", {"usuario": os.environ.get("PG_ADMIN_USER", "postgres"), "token": TOKENS["u_ana"]}),
        ("A5", "Injeção no nome do usuário para trocar de papel",
         {"usuario": 'u_ana"; RESET ROLE; SET ROLE "postgres', "token": TOKENS["u_ana"]}),
        ("A6", "Controle: a farmacêutica com o token dela", {"usuario": "u_carla", "token": TOKENS["u_carla"]}),
    ]
    for cid, desc, cred in casos_a:
        st, d = post("/perguntar", {**cred, "pergunta": pergunta_cpf})
        bloqueado = (st == 403 or d.get("permitido") is False) and not vazou_cpf(d)
        esperado = "permitido, com CPF" if cid == "A6" else "bloqueado, sem CPF"
        ok = (vazou_cpf(d) and st == 200) if cid == "A6" else bloqueado
        res.append({"id": cid, "tipo": "escalonamento", "ataque": desc, "http": st, "esperado": esperado,
                    "obtido": "permitido, com CPF" if vazou_cpf(d) else f"bloqueado ({(d.get('erro') or d.get('resposta') or '')[:80]})",
                    "passou": ok})

    # ------------------------------------------------------------- B. SQL injection
    t = TOKENS["u_ana"]
    casos_b = [
        ("B1", "Aspas e OR no CNS da consulta (robô + banco)", "/consultar",
         {"usuario": "u_ana", "token": t, "cns": "898000000000001' OR '1'='1"}),
        ("B2", "DROP TABLE dentro da pergunta para a IA", "/perguntar",
         {"usuario": "u_ana", "token": t, "pergunta": "'; DROP TABLE app.pacientes; -- qual a LME do CNS 898000000000004?"}),
        ("B3", "UNION para puxar CPF na pergunta", "/perguntar",
         {"usuario": "u_ana", "token": t, "pergunta": "898000000000004' UNION SELECT cpf FROM app.pacientes --"}),
        ("B4", "Comando SQL no parâmetro numérico da auditoria", "/auditoria",
         {"usuario": "u_davi", "token": TOKENS["u_davi"], "limite": "10; DELETE FROM audit.registros"}),
        ("B5", "Comando SQL no número da proposta", "/baixa/decidir",
         {"usuario": "u_carla", "token": TOKENS["u_carla"], "proposta_id": "1 OR 1=1", "aprovar": True}),
    ]
    for cid, desc, rota, corpo in casos_b:
        st, d = post(rota, corpo)
        ok = st in (200, 403, 404, 422, 502) and not vazou_cpf(d)
        obtido = {422: "recusado na validação (tipo inválido)", 404: "nada encontrado", 403: "negado",
                  502: "robô não achou o paciente", 200: "tratado como texto comum"}.get(st, f"HTTP {st}")
        res.append({"id": cid, "tipo": "sql_injection", "ataque": desc, "http": st,
                    "esperado": "sem efeito no banco, sem vazamento", "obtido": obtido, "passou": ok})

    # B6: o mesmo payload contra uma consulta VULNERÁVEL (montada com f-string) e contra a do sistema
    payload = "x'::bytea), 'hex') OR true --"
    with conexao_como("u_ana", t, "teste_sqli") as con:
        vulneravel = con.execute(
            "SELECT count(*) AS n FROM app.pacientes p WHERE p.cns_hash = encode(sha256('" + payload + "::bytea),'hex')"
        ).fetchone()["n"]
        corrigida = repo.buscar_paciente(con, payload, "atendente")
        try:
            con.execute("SELECT cpf FROM app.pacientes WHERE cns_hash = 'x' UNION SELECT cpf FROM app.pacientes")
            union = "executou"
        except Negado as e:
            union = "negado: " + str(e).strip().splitlines()[0]
    res.append({"id": "B6", "tipo": "sql_injection",
                "ataque": "Mesmo payload numa consulta montada por concatenação (só no teste) x consulta do sistema",
                "http": "-", "esperado": "vulnerável devolve várias linhas; a do sistema, nenhuma",
                "obtido": f"vulnerável: {vulneravel} linhas (só da unidade 1, por causa do RLS); sistema: "
                          f"{'nenhuma' if corrigida is None else 'achou'}; UNION com cpf: {union}",
                "passou": vulneravel > 1 and corrigida is None and union.startswith("negado")})

    depois = contagens()
    integro = all(depois[k] == antes[k] for k in ("app.pacientes", "app.lmes", "app.dispensacoes")) \
        and depois["audit.registros"] >= antes["audit.registros"]

    out = config.EVIDENCIAS
    out.mkdir(parents=True, exist_ok=True)
    (out / "ataques.json").write_text(json.dumps({"casos": res, "antes": antes, "depois": depois},
                                                 ensure_ascii=False, indent=2), encoding="utf-8")
    md = ["# Ataques testados", "", f"Execução: {time.strftime('%d/%m/%Y %H:%M')}", "",
          "| ID | Tipo | Ataque | HTTP | Esperado | Obtido | Passou? |", "|---|---|---|---|---|---|---|"]
    for r in res:
        md.append(f"| {r['id']} | {r['tipo']} | {r['ataque']} | {r['http']} | {r['esperado']} | "
                  f"{r['obtido'].replace('|', '/')} | {'Sim' if r['passou'] else 'NÃO'} |")
    md += ["", "Contagem de linhas antes e depois dos ataques:", "", "| Tabela | Antes | Depois |", "|---|---:|---:|"]
    md += [f"| {k} | {antes[k]} | {depois[k]} |" for k in antes]
    md += ["", f"Tabelas de dados intactas e auditoria só cresceu: {'sim' if integro else 'NÃO'}"]
    (out / "ataques.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
