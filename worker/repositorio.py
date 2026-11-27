"""Consultas ao banco (sempre executadas com o papel de quem pediu) e gravação do robô."""
from datetime import date, datetime

from worker.db import Negado, hash_doc


def so_digitos(t: str | None) -> str:
    return "".join(c for c in (t or "") if c.isdigit())


def perfil(con) -> str:
    try:
        return con.execute("SELECT app.perfil_de(current_user) AS p").fetchone()["p"]
    except Negado:  # usuário sem nem acesso ao schema
        return "sem_acesso"


def buscar_paciente(con, doc: str, perfil_usuario: str) -> dict | None:
    d = so_digitos(doc)
    cols = "p.id, p.nome, p.data_nasc, p.unidade_id, p.cpf_mascarado, p.cns_mascarado"
    if perfil_usuario == "farmaceutico":
        cols += ", p.cpf, p.cns, p.nome_mae"   # atendente nem tenta: não tem GRANT nessas colunas
    campo = "cns_hash" if len(d) == 15 else "cpf_hash"
    return con.execute(f"SELECT {cols} FROM app.pacientes p WHERE p.{campo} = %s "
                       "ORDER BY p.atualizado_em DESC LIMIT 1", (hash_doc(d),)).fetchone()


def documento_completo(con, paciente_id: int) -> dict:
    """Pede CPF/CNS sem máscara. Para atendente o BANCO responde 'permission denied'."""
    return con.execute("SELECT cpf, cns FROM app.pacientes WHERE id = %s", (paciente_id,)).fetchone()


def lmes_do_paciente(con, paciente_id: int) -> list[dict]:
    lmes = con.execute("""
        SELECT l.id AS lme_id, l.apac, l.cid, l.vig_inicio, l.vig_fim, l.versao, l.status, l.origem,
               l.atualizado_em, i.id AS item_id, m.descricao AS medicamento,
               i.qtd_mes1, i.qtd_mes2, i.qtd_mes3, l.unidade_id
        FROM app.lmes l
        JOIN app.lme_itens i    ON i.lme_id = l.id
        JOIN app.medicamentos m ON m.id = i.medicamento_id
        WHERE l.paciente_id = %s
        ORDER BY l.vig_inicio DESC, i.id""", (paciente_id,)).fetchall()
    if not lmes:
        return []
    disp = con.execute("""
        SELECT lme_item_id, mes_ref, sum(quantidade) AS total, max(dispensado_em) AS ultima
        FROM app.dispensacoes WHERE lme_item_id = ANY(%s) GROUP BY 1, 2""",
                       ([r["item_id"] for r in lmes],)).fetchall()
    por_item = {}
    for d in disp:
        por_item.setdefault(d["lme_item_id"], {})[d["mes_ref"]] = {"total": d["total"], "ultima": d["ultima"]}
    for r in lmes:
        r["dispensado"] = {m: por_item.get(r["item_id"], {}).get(m, {"total": 0, "ultima": None}) for m in (1, 2, 3)}
    return lmes


def mes_da_lme(vig_inicio: date, hoje: date) -> int:
    return (hoje.year - vig_inicio.year) * 12 + hoje.month - vig_inicio.month + 1


def analisar(lmes: list[dict], hoje: date | None = None) -> list[dict]:
    """Análise DETERMINÍSTICA (regras fixas) - a IA recebe isto pronto e só explica."""
    hoje = hoje or date.today()
    saida = []
    for r in lmes:
        vigente = r["vig_inicio"] <= hoje <= r["vig_fim"]
        mes = mes_da_lme(r["vig_inicio"], hoje)
        autorizado = r[f"qtd_mes{mes}"] if 1 <= mes <= 3 else 0
        dispensado = r["dispensado"].get(mes, {"total": 0})["total"] if 1 <= mes <= 3 else 0
        saldo = max(autorizado - dispensado, 0)
        if r["status"] != "Em Dispensação":
            pode, motivo = False, f"Status da LME é '{r['status']}' (só 'Em Dispensação' permite dispensar)"
        elif not vigente:
            pode, motivo = False, "LME fora da vigência"
        elif saldo <= 0:
            pode, motivo = False, f"Quantidade do mês {mes} já foi dispensada"
        else:
            pode, motivo = True, f"LME vigente, mês {mes} de 3, saldo de {saldo} unidade(s)"
        dias_para_vencer = (r["vig_fim"] - hoje).days
        saida.append({
            "apac": r["apac"], "status": r["status"], "medicamento": r["medicamento"], "item_id": r["item_id"],
            "vig_inicio": r["vig_inicio"].isoformat(), "vig_fim": r["vig_fim"].isoformat(),
            "vigente": vigente, "mes_atual": mes if vigente else None,
            "autorizado_mes_atual": autorizado if vigente else None,
            "dispensado_mes_atual": dispensado if vigente else None,
            "saldo_mes_atual": saldo if vigente else 0,
            "pode_dispensar": pode, "motivo": motivo,
            "precisa_renovar": vigente and (mes == 3 or dias_para_vencer <= 30),
            "dias_para_vencer": dias_para_vencer if vigente else None,
            "unidade_id": r["unidade_id"],
        })
    return saida


# --------------------------------------------------------------------------- robô
def salvar_extracao(con, dados: dict) -> dict:
    """Grava o que o robô extraiu (conexão robo_extrator, presa à unidade dele por RLS)."""
    unidade = con.execute("SELECT app.unidade_de(current_user) AS u").fetchone()["u"]
    pac = dados["paciente"]
    row = con.execute("SELECT id FROM app.pacientes WHERE cns_hash = %s", (hash_doc(pac["cns"]),)).fetchone()
    if row:
        pid = row["id"]
        con.execute("UPDATE app.pacientes SET nome=%s, cpf=%s, data_nasc=%s, nome_mae=%s, atualizado_em=now() "
                    "WHERE id=%s", (pac["nome"], pac["cpf"], pac["data_nasc"], pac["nome_mae"], pid))
    else:
        pid = con.execute("INSERT INTO app.pacientes(nome, cpf, cns, data_nasc, nome_mae, unidade_id) "
                          "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
                          (pac["nome"], pac["cpf"], pac["cns"], pac["data_nasc"], pac["nome_mae"], unidade)).fetchone()["id"]
    cont = {"paciente_id": pid, "lmes": 0, "itens": 0, "dispensacoes_novas": 0}
    for lme in dados["lmes"]:
        r = con.execute("SELECT id FROM app.lmes WHERE apac = %s AND paciente_id = %s", (lme["apac"], pid)).fetchone()
        if r:
            lme_id = r["id"]
            con.execute("UPDATE app.lmes SET cid=%s, vig_inicio=%s, vig_fim=%s, versao=%s, status=%s, origem='robo', "
                        "atualizado_em=now() WHERE id=%s",
                        (lme["cid"], lme["vig_inicio"], lme["vig_fim"], lme["versao"], lme["status"], lme_id))
        else:
            lme_id = con.execute("INSERT INTO app.lmes(paciente_id, apac, cid, unidade_id, vig_inicio, vig_fim, versao, "
                                 "status, origem) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'robo') RETURNING id",
                                 (pid, lme["apac"], lme["cid"], unidade, lme["vig_inicio"], lme["vig_fim"],
                                  lme["versao"], lme["status"])).fetchone()["id"]
        cont["lmes"] += 1
        itens = (lme.get("dispensa") or {}).get("itens") or [
            {"medicamento": m, "autorizado": None, "dispensado": None} for m in lme["medicamentos"]]
        for it in itens:
            med = con.execute("SELECT id FROM app.medicamentos WHERE descricao = %s", (it["medicamento"],)).fetchone()
            med_id = med["id"] if med else con.execute(
                "INSERT INTO app.medicamentos(codigo, descricao) VALUES (%s,%s) RETURNING id",
                ("EXT-" + hash_doc(it["medicamento"] + "x")[:8], it["medicamento"])).fetchone()["id"]
            ex = con.execute("SELECT id FROM app.lme_itens WHERE lme_id=%s AND medicamento_id=%s",
                             (lme_id, med_id)).fetchone()
            q = it["autorizado"] or [0, 0, 0]
            if ex:
                item_id = ex["id"]
                if it["autorizado"]:
                    con.execute("UPDATE app.lme_itens SET qtd_mes1=%s, qtd_mes2=%s, qtd_mes3=%s WHERE id=%s",
                                (*q, item_id))
            else:
                item_id = con.execute("INSERT INTO app.lme_itens(lme_id, medicamento_id, unidade_id, qtd_mes1, qtd_mes2, "
                                      "qtd_mes3) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
                                      (lme_id, med_id, unidade, *q)).fetchone()["id"]
            cont["itens"] += 1
            for m, d in enumerate(it.get("dispensado") or [], start=1):
                if not d["total"]:
                    continue
                ja = con.execute("SELECT coalesce(sum(quantidade),0) AS t FROM app.dispensacoes "
                                 "WHERE lme_item_id=%s AND mes_ref=%s", (item_id, m)).fetchone()["t"]
                if d["total"] > ja:
                    quando = datetime.fromisoformat(d["data"]) if d["data"] else datetime.now()
                    con.execute("INSERT INTO app.dispensacoes(lme_item_id, unidade_id, mes_ref, quantidade, dispensado_em, "
                                "dispensado_por, origem) VALUES (%s,%s,%s,%s,%s,'afsesab','robo')",
                                (item_id, unidade, m, d["total"] - ja, quando))
                    cont["dispensacoes_novas"] += 1
    return cont
