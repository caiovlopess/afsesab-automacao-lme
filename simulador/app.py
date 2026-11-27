"""
SIMULADOR LOCAL do fluxo de LME do AFSESAB - SOMENTE PARA TESTES.

Reproduz as telas usadas no dia a dia (Listagem de LME -> LME do Paciente ->
Dispensar -> Imprimir RME) com PACIENTES FICTÍCIOS, para que o robô possa
ser desenvolvido e testado sem tocar no sistema real nem em dados reais.
Não é o produto do projeto: é o "dublê" do sistema externo.
"""
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from seed import criar_e_popular

BASE = Path(__file__).parent
DB_PATH = os.environ.get("SIM_DB", str(BASE / "afsesab_sim.db"))
SIM_USUARIO = os.environ.get("SIM_USUARIO")
SIM_SENHA = os.environ.get("SIM_SENHA")
UNIDADE = "FARMÁCIA REGIONAL A (FICTÍCIA)"

if not SIM_USUARIO or not SIM_SENHA:
    raise RuntimeError("Defina SIM_USUARIO e SIM_SENHA no .env")

app = FastAPI(title="Simulador AFSESAB (dados fictícios)", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(BASE / "templates"))
SESSOES: dict[str, str] = {}


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


criar_e_popular(DB_PATH)


def br(d: str | None) -> str:
    if not d:
        return ""
    return datetime.strptime(d[:10], "%Y-%m-%d").strftime("%d/%m/%Y")


def fmt_cpf(c: str) -> str:
    return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}"


templates.env.filters["br"] = br
templates.env.filters["cpf"] = fmt_cpf


def mes_atual(vig_inicio: str, hoje: date | None = None) -> int:
    hoje = hoje or date.today()
    ini = datetime.strptime(vig_inicio, "%Y-%m-%d").date()
    return (hoje.year - ini.year) * 12 + hoje.month - ini.month + 1


def logado(request: Request) -> bool:
    return request.cookies.get("sim_sessao") in SESSOES


def ctx(request: Request, **kw):
    return {"request": request, "unidade": UNIDADE, "operador": SESSOES.get(request.cookies.get("sim_sessao"), ""), **kw}


# ------------------------------------------------------------------ login
@app.get("/", response_class=HTMLResponse)
def raiz():
    return RedirectResponse("/lme", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_get(request: Request, erro: str = ""):
    return templates.TemplateResponse(request, "login.html", ctx(request, erro=erro))


@app.post("/login")
def login_post(usuario: str = Form(...), senha: str = Form(...)):
    if not (secrets.compare_digest(usuario, SIM_USUARIO) and secrets.compare_digest(senha, SIM_SENHA)):
        return RedirectResponse("/login?erro=1", status_code=303)
    token = secrets.token_urlsafe(24)
    SESSOES[token] = usuario
    r = RedirectResponse("/lme", status_code=303)
    r.set_cookie("sim_sessao", token, httponly=True, samesite="strict")
    return r


@app.get("/logout")
def logout(request: Request):
    SESSOES.pop(request.cookies.get("sim_sessao"), None)
    return RedirectResponse("/login", status_code=303)


# ------------------------------------------------------------------ listagem
@app.get("/lme", response_class=HTMLResponse)
def listagem(request: Request, nome: str = "", cns: str = "", cpf: str = "", buscar: str = ""):
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    resultados = None
    if buscar:
        filtros, args = [], []
        if nome.strip():
            filtros.append("nome LIKE ?"); args.append(f"%{nome.strip().upper()}%")
        if cns.strip():
            filtros.append("cns = ?"); args.append("".join(ch for ch in cns if ch.isdigit()))
        if cpf.strip():
            filtros.append("cpf = ?"); args.append("".join(ch for ch in cpf if ch.isdigit()))
        with db() as con:
            if filtros:
                resultados = con.execute(
                    f"SELECT * FROM pacientes WHERE {' AND '.join(filtros)} ORDER BY nome LIMIT 50", args).fetchall()
            else:
                resultados = []
    return templates.TemplateResponse(request, "listagem.html", ctx(request, titulo="LME", resultados=resultados,
                                                           nome=nome, cns=cns, cpf=cpf))


# ------------------------------------------------------------------ LME do paciente
@app.get("/lme/paciente/{pid}", response_class=HTMLResponse)
def lme_paciente(request: Request, pid: int, msg: str = "", erro: str = ""):
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        pac = con.execute("SELECT * FROM pacientes WHERE id = ?", (pid,)).fetchone()
        lmes = con.execute("SELECT * FROM lmes WHERE paciente_id = ? ORDER BY vig_inicio DESC", (pid,)).fetchall()
        itens = {l["id"]: con.execute("SELECT * FROM lme_itens WHERE lme_id = ?", (l["id"],)).fetchall() for l in lmes}
    return templates.TemplateResponse(request, "paciente.html", ctx(request, titulo="LME do Paciente", pac=pac,
                                                           lmes=lmes, itens=itens, msg=msg, erro=erro))


# ------------------------------------------------------------------ dispensar
def carregar_dispensacao(con, lme_id: int):
    lme = con.execute("SELECT l.*, p.nome, p.cns, p.cpf, p.id AS pid FROM lmes l JOIN pacientes p ON p.id = l.paciente_id "
                      "WHERE l.id = ?", (lme_id,)).fetchone()
    itens = []
    for it in con.execute("SELECT * FROM lme_itens WHERE lme_id = ?", (lme_id,)).fetchall():
        anteriores = {}
        for m in (1, 2, 3):
            r = con.execute("SELECT max(data) AS data, coalesce(sum(quantidade),0) AS total FROM dispensacoes "
                            "WHERE lme_item_id = ? AND mes = ?", (it["id"], m)).fetchone()
            anteriores[m] = {"data": r["data"], "total": r["total"]}
        itens.append({"it": it, "ant": anteriores})
    return lme, itens


@app.get("/dispensar/{lme_id}", response_class=HTMLResponse)
def dispensar_get(request: Request, lme_id: int, ok: str = "", erro: str = "", msg: str = ""):
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        lme, itens = carregar_dispensacao(con, lme_id)
    return templates.TemplateResponse(request, "dispensar.html", ctx(request, titulo="Dispensar", lme=lme, itens=itens,
                                                            mes=mes_atual(lme["vig_inicio"]), ok=ok, erro=erro, msg=msg))


@app.post("/dispensar/{lme_id}")
async def dispensar_post(request: Request, lme_id: int):
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    operador = SESSOES[request.cookies["sim_sessao"]]
    with db() as con:
        lme, itens = carregar_dispensacao(con, lme_id)
        mes = mes_atual(lme["vig_inicio"])
        if lme["status"] != "Em Dispensação":
            return RedirectResponse(f"/dispensar/{lme_id}?erro=LME não está em dispensação", status_code=303)
        if not 1 <= mes <= 3:
            return RedirectResponse(f"/dispensar/{lme_id}?erro=Fora da vigência da LME", status_code=303)
        feitos = []
        for x in itens:
            it = x["it"]
            autorizado = it[f"qtd_mes{mes}"]
            saldo = autorizado - x["ant"][mes]["total"]
            tipo = form.get(f"tipo_{it['id']}", "automatico")
            if tipo == "manual":
                try:
                    q = int(form.get(f"dispensar_{it['id']}_{mes}") or 0)
                except ValueError:
                    return RedirectResponse(f"/dispensar/{lme_id}?erro=Quantidade inválida", status_code=303)
            else:
                q = saldo
            if q <= 0:
                continue
            if q > saldo:
                return RedirectResponse(f"/dispensar/{lme_id}?erro=Quantidade acima do autorizado para o mês {mes} "
                                        f"(saldo {saldo})", status_code=303)
            if q > it["estoque"]:
                return RedirectResponse(f"/dispensar/{lme_id}?erro=Estoque insuficiente", status_code=303)
            con.execute("INSERT INTO dispensacoes(lme_item_id, mes, quantidade, data, operador) VALUES (?,?,?,?,?)",
                        (it["id"], mes, q, date.today().isoformat(), operador))
            con.execute("UPDATE lme_itens SET estoque = estoque - ? WHERE id = ?", (q, it["id"]))
            feitos.append(f"{q}x {it['medicamento']}")
        if not feitos:
            return RedirectResponse(f"/dispensar/{lme_id}?erro=Nada a dispensar no mês {mes}", status_code=303)
        protocolo = con.execute("SELECT max(id) FROM dispensacoes").fetchone()[0]
    return RedirectResponse(f"/dispensar/{lme_id}?ok={protocolo}", status_code=303)


# ------------------------------------------------------------------ estorno e histórico
@app.post("/dispensar/{lme_id}/estornar")
def estornar(request: Request, lme_id: int):
    """Desfaz a última dispensação do mês atual da LME e devolve ao estoque."""
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        lme = con.execute("SELECT * FROM lmes WHERE id = ?", (lme_id,)).fetchone()
        mes = mes_atual(lme["vig_inicio"])
        ult = con.execute("SELECT d.* FROM dispensacoes d JOIN lme_itens i ON i.id = d.lme_item_id "
                          "WHERE i.lme_id = ? AND d.mes = ? ORDER BY d.id DESC LIMIT 1", (lme_id, mes)).fetchone()
        if not ult:
            return RedirectResponse(f"/dispensar/{lme_id}?erro=Não há dispensação no mês {mes} para estornar",
                                    status_code=303)
        con.execute("DELETE FROM dispensacoes WHERE id = ?", (ult["id"],))
        con.execute("UPDATE lme_itens SET estoque = estoque + ? WHERE id = ?", (ult["quantidade"], ult["lme_item_id"]))
    return RedirectResponse(f"/dispensar/{lme_id}?msg=Estorno realizado: {ult['quantidade']} unidade(s) do mês {mes} "
                            f"(protocolo {ult['id']}) devolvidas ao estoque", status_code=303)


@app.get("/historico/{lme_id}", response_class=HTMLResponse)
def historico(request: Request, lme_id: int):
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        lme = con.execute("SELECT l.*, p.nome, p.id AS pid FROM lmes l JOIN pacientes p ON p.id = l.paciente_id "
                          "WHERE l.id = ?", (lme_id,)).fetchone()
        linhas = con.execute("SELECT d.*, i.medicamento FROM dispensacoes d JOIN lme_itens i ON i.id = d.lme_item_id "
                             "WHERE i.lme_id = ? ORDER BY d.id DESC", (lme_id,)).fetchall()
    return templates.TemplateResponse(request, "historico.html", ctx(request, titulo="Histórico de dispensações",
                                                                      lme=lme, linhas=linhas))


# ------------------------------------------------------------------ ciclo de vida da LME
def _voltar_paciente(con, lme_id: int, chave: str, texto: str):
    pid = con.execute("SELECT paciente_id FROM lmes WHERE id = ?", (lme_id,)).fetchone()[0]
    return RedirectResponse(f"/lme/paciente/{pid}?{chave}={texto}", status_code=303)


@app.post("/lme/{lme_id}/encerrar")
def encerrar(request: Request, lme_id: int):
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        lme = con.execute("SELECT * FROM lmes WHERE id = ?", (lme_id,)).fetchone()
        if lme["status"] == "LME Encerrado":
            return _voltar_paciente(con, lme_id, "erro", "Esta LME já está encerrada")
        con.execute("UPDATE lmes SET status = 'LME Encerrado' WHERE id = ?", (lme_id,))
        return _voltar_paciente(con, lme_id, "msg", f"LME {lme['apac']} encerrada")


@app.post("/lme/{lme_id}/renovar")
def renovar(request: Request, lme_id: int):
    """Gera a LME de renovação: começa no mês seguinte ao fim da atual, aguardando avaliação."""
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        lme = con.execute("SELECT * FROM lmes WHERE id = ?", (lme_id,)).fetchone()
        ja = con.execute("SELECT apac FROM lmes WHERE paciente_id = ? AND vig_inicio > ? AND status IN "
                         "('Aguardando Avaliação','Em Dispensação')", (lme["paciente_id"], lme["vig_inicio"])).fetchone()
        if ja:
            return _voltar_paciente(con, lme_id, "erro", f"Já existe renovação (APAC {ja['apac']})")
        fim = datetime.strptime(lme["vig_fim"], "%Y-%m-%d").date()
        ini = max(fim + timedelta(days=1), date.today().replace(day=1))
        novo_fim = date(ini.year + (ini.month + 2) // 12, (ini.month + 2) % 12 + 1, 1) - timedelta(days=1)
        apac = str(int(con.execute("SELECT max(apac) FROM lmes").fetchone()[0]) + 7)
        maior, menor = (lme["versao"] or "1/5.0").split("/", 1)
        novo = con.execute("INSERT INTO lmes(paciente_id,cid,apac,estabelecimento,cnes,vig_inicio,vig_fim,versao,status) "
                           "VALUES (?,?,?,?,?,?,?,?, 'Aguardando Avaliação')",
                           (lme["paciente_id"], lme["cid"], apac, lme["estabelecimento"], lme["cnes"], ini.isoformat(),
                            novo_fim.isoformat(), f"{int(maior) + 1}/{menor}")).lastrowid
        for it in con.execute("SELECT * FROM lme_itens WHERE lme_id = ?", (lme_id,)).fetchall():
            con.execute("INSERT INTO lme_itens(lme_id,medicamento,qtd_mes1,qtd_mes2,qtd_mes3,lote,lote_venc,estoque) "
                        "VALUES (?,?,?,?,?,?,?,?)", (novo, it["medicamento"], it["qtd_mes1"], it["qtd_mes2"],
                                                     it["qtd_mes3"], it["lote"], it["lote_venc"], it["estoque"]))
        return _voltar_paciente(con, lme_id, "msg", f"Renovação gerada: APAC {apac}, aguardando avaliação")


@app.post("/lme/{lme_id}/avaliar")
async def avaliar(request: Request, lme_id: int):
    """Avaliação da LME pendente: autorizar, devolver ou indeferir."""
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    decisao = (await request.form()).get("decisao")
    novo = {"autorizar": "Em Dispensação", "devolver": "Devolvida", "indeferir": "Indeferida"}.get(decisao)
    with db() as con:
        lme = con.execute("SELECT * FROM lmes WHERE id = ?", (lme_id,)).fetchone()
        if not novo or lme["status"] != "Aguardando Avaliação":
            return _voltar_paciente(con, lme_id, "erro", "Só LME aguardando avaliação pode ser avaliada")
        con.execute("UPDATE lmes SET status = ? WHERE id = ?", (novo, lme_id))
        return _voltar_paciente(con, lme_id, "msg", f"LME {lme['apac']}: {novo}")


# ------------------------------------------------------------------ RME
@app.get("/rme/{lme_id}", response_class=HTMLResponse)
def rme(request: Request, lme_id: int):
    if not logado(request):
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        lme, itens = carregar_dispensacao(con, lme_id)
        meses = {}
        for m in (1, 2, 3):
            linhas = []
            for x in itens:
                it = x["it"]
                ds = con.execute("SELECT * FROM dispensacoes WHERE lme_item_id = ? AND mes = ? ORDER BY id",
                                 (it["id"], m)).fetchall()
                linhas.append({"it": it, "autorizado": it[f"qtd_mes{m}"], "disp": ds})
            meses[m] = linhas
    return templates.TemplateResponse(request, "rme.html", { "lme": lme, "meses": meses,
                                                   "unidade": UNIDADE})
