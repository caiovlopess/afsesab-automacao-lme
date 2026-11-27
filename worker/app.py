"""
Worker local (API interna, só escuta em 127.0.0.1 / rede do Docker).
Não é site nem aplicação web: é o "motor" que o n8n e a CLI chamam.

Endpoints:
  POST /consultar       robô extrai a LME no sistema e grava no banco; devolve o que o PERFIL pode ver
  POST /perguntar       agente de IA (RAG + banco com o perfil do usuário)
  POST /baixa/propor    cria proposta de baixa (saldo do mês atual)
  POST /baixa/pendentes lista propostas
  POST /baixa/decidir   farmacêutico aprova/rejeita; se aprovada, o robô executa a baixa
  POST /auditoria       trilha de auditoria (só auditor)
"""
import threading
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ia import agente
from robo.robo_lme import ErroRobo, RoboAFSESAB
from worker import repositorio as repo
from worker.db import Negado, SemPermissao, auditar, conexao_como, conexao_robo, hash_doc

app = FastAPI(title="Worker LME (interno)", docs_url="/docs")
TRAVA_ROBO = threading.Lock()   # um navegador por vez


class Pedido(BaseModel):
    usuario: str = Field(..., examples=["u_ana"])
    token: str | None = Field(None, description="token pessoal do usuário (tokens.local.json)")


class PedidoConsulta(Pedido):
    cns: str | None = None
    cpf: str | None = None
    rme: bool = False


class PedidoPergunta(Pedido):
    pergunta: str
    prompt_versao: str | None = None


class PedidoProposta(Pedido):
    cns: str
    atualizar: bool = True


class PedidoDecisao(Pedido):
    proposta_id: int
    aprovar: bool = True


class PedidoAuditoria(Pedido):
    limite: int = 30


@app.exception_handler(SemPermissao)
def _sem_permissao(_, e: SemPermissao):
    return JSONResponse(status_code=403, content={"permitido": False, "erro": str(e)})


@app.exception_handler(Negado)
def _negado_banco(_, e: Negado):
    return JSONResponse(status_code=403, content={"permitido": False, "erro": f"Negado pelo banco: {str(e).strip()}"})


def negar(con, acao, pergunta, detalhe, msg):
    auditar(con, acao, pergunta, False, 0, detalhe)
    raise HTTPException(status_code=403, detail={"permitido": False, "erro": msg})


def visao_do_usuario(con, doc: str, perfil: str) -> dict:
    pac = repo.buscar_paciente(con, doc, perfil)
    if not pac:
        return {"paciente": None, "analise": []}
    lmes = repo.lmes_do_paciente(con, pac["id"])
    return {"paciente": pac, "analise": repo.analisar(lmes)}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/consultar")
def consultar(p: PedidoConsulta):
    doc = p.cns or p.cpf
    if not doc:
        raise HTTPException(400, "Informe cns ou cpf")
    pergunta = f"consulta LME {doc}"
    with conexao_como(p.usuario, p.token, "consulta_lme_robo", pergunta) as con:
        perfil = repo.perfil(con)
        # o robô NÃO pode ser usado para contornar permissão: checa antes de abrir o navegador
        if perfil not in ("atendente", "farmaceutico"):
            negar(con, "consulta_lme_robo", pergunta, {"perfil": perfil, "motivo": "perfil sem acesso a LME"},
                  f"Perfil '{perfil}' não pode consultar LME")
        t0 = time.perf_counter()
        try:
            with TRAVA_ROBO, RoboAFSESAB() as robo:
                extraido = robo.consultar(cns=p.cns, cpf=p.cpf, ler_rme=p.rme)
        except ErroRobo as e:
            auditar(con, "consulta_lme_robo", pergunta, True, 0, {"perfil": perfil, "erro_robo": str(e)})
            raise HTTPException(502, f"Robô: {e}")
        tempo_robo = round(time.perf_counter() - t0, 2)
        gravado = None
        if extraido["encontrado"]:
            with conexao_robo() as cr:
                gravado = repo.salvar_extracao(cr, extraido)
                auditar(cr, "robo_extracao", pergunta, True, gravado["lmes"],
                        {"solicitante": p.usuario, "gravado": gravado, "tempo_s": extraido["tempo_s"]})
        visao = visao_do_usuario(con, doc, perfil)
        auditar(con, "consulta_lme_robo", pergunta, True, len(visao["analise"]),
                {"perfil": perfil, "doc_hash": hash_doc(doc)[:16], "encontrado_no_sistema": extraido["encontrado"],
                 "tempo_robo_s": tempo_robo, "apacs": [a["apac"] for a in visao["analise"]]})
        resp = {"usuario": p.usuario, "perfil": perfil, "permitido": True,
                "encontrado_no_sistema": extraido["encontrado"], "tempo_robo_s": tempo_robo, **visao}
        if p.rme and perfil == "farmaceutico" and extraido["encontrado"]:
            resp["rme_texto"] = [l.get("rme_texto") for l in extraido["lmes"] if l.get("rme_texto")]
        return resp


@app.post("/perguntar")
def perguntar(p: PedidoPergunta):
    return agente.responder(p.usuario, p.token, p.pergunta, p.prompt_versao)


@app.post("/baixa/propor")
def propor(p: PedidoProposta):
    if p.atualizar:
        consultar(PedidoConsulta(usuario=p.usuario, token=p.token, cns=p.cns))
    pergunta = f"propor baixa {p.cns}"
    with conexao_como(p.usuario, p.token, "baixa_propor", pergunta) as con:
        perfil = repo.perfil(con)
        try:
            visao = visao_do_usuario(con, p.cns, perfil)
        except Negado as e:
            negar(con, "baixa_propor", pergunta, {"perfil": perfil, "erro": str(e)}, "Sem permissão")
        if not visao["paciente"]:
            raise HTTPException(404, "Paciente não encontrado na sua unidade")
        criadas, recusadas = [], []
        for a in visao["analise"]:
            if not a["pode_dispensar"]:
                if a["status"] == "Em Dispensação":
                    recusadas.append({"apac": a["apac"], "medicamento": a["medicamento"], "motivo": a["motivo"]})
                continue
            ja = con.execute("SELECT id FROM app.propostas_baixa WHERE lme_item_id=%s AND mes_ref=%s "
                             "AND status IN ('pendente','aprovada')", (a["item_id"], a["mes_atual"])).fetchone()
            if ja:
                recusadas.append({"apac": a["apac"], "medicamento": a["medicamento"],
                                  "motivo": f"já existe proposta #{ja['id']} em aberto"})
                continue
            try:
                r = con.execute("""INSERT INTO app.propostas_baixa(lme_item_id, unidade_id, apac, cns_hash, medicamento,
                                   mes_ref, quantidade) VALUES (%s,%s,%s,%s,%s,%s,%s)
                                   RETURNING id, apac, medicamento, mes_ref, quantidade, status, proposto_por""",
                                (a["item_id"], a["unidade_id"], a["apac"], hash_doc(p.cns), a["medicamento"],
                                 a["mes_atual"], a["saldo_mes_atual"])).fetchone()
                criadas.append(r)
            except Negado as e:
                negar(con, "baixa_propor", pergunta, {"perfil": perfil, "erro": str(e)}, "Sem permissão para propor")
        auditar(con, "baixa_propor", pergunta, True, len(criadas),
                {"perfil": perfil, "propostas": [c["id"] for c in criadas], "recusadas": recusadas})
        return {"usuario": p.usuario, "perfil": perfil, "propostas_criadas": criadas, "nao_propostas": recusadas}


@app.post("/baixa/pendentes")
def pendentes(p: Pedido):
    with conexao_como(p.usuario, p.token, "baixa_listar") as con:
        try:
            rows = con.execute("""SELECT id, apac, medicamento, mes_ref, quantidade, status, proposto_por,
                                  proposto_em, decidido_por, executado_em, detalhe
                                  FROM app.propostas_baixa ORDER BY id DESC LIMIT 50""").fetchall()
        except Negado as e:
            negar(con, "baixa_listar", None, {"erro": str(e)}, "Sem permissão para ver propostas")
        auditar(con, "baixa_listar", None, True, len(rows), {})
        return {"usuario": p.usuario, "propostas": rows}


def executar_baixa(proposta_id: int) -> dict:
    """Executada pelo robô, que só enxerga propostas com status 'aprovada'."""
    with conexao_robo() as cr:
        pr = cr.execute("""SELECT pb.id, pb.apac, pb.medicamento, pb.quantidade, pb.mes_ref, pb.lme_item_id,
                                  pb.unidade_id, pb.decidido_por, p.cns
                           FROM app.propostas_baixa pb
                           JOIN app.lme_itens i ON i.id = pb.lme_item_id
                           JOIN app.lmes l      ON l.id = i.lme_id
                           JOIN app.pacientes p ON p.id = l.paciente_id
                           WHERE pb.id = %s AND pb.status = 'aprovada'""", (proposta_id,)).fetchone()
        if not pr:
            return {"ok": False, "mensagem": "Proposta não está aprovada"}
        try:
            with TRAVA_ROBO, RoboAFSESAB() as robo:
                r = robo.dispensar(pr["cns"], pr["apac"], pr["medicamento"], pr["quantidade"])
        except ErroRobo as e:
            r = {"ok": False, "mensagem": str(e)}
        if r["ok"]:
            cr.execute("UPDATE app.propostas_baixa SET status='executada', detalhe=%s WHERE id=%s",
                       (f"protocolo {r['protocolo']}", proposta_id))
            cr.execute("""INSERT INTO app.dispensacoes(lme_item_id, unidade_id, mes_ref, quantidade, dispensado_em,
                          dispensado_por, origem) VALUES (%s,%s,%s,%s,now(),%s,'robo')""",
                       (pr["lme_item_id"], pr["unidade_id"], r["mes_ref"], pr["quantidade"], pr["decidido_por"]))
        else:
            cr.execute("UPDATE app.propostas_baixa SET status='erro', detalhe=%s WHERE id=%s",
                       (r["mensagem"][:500], proposta_id))
        auditar(cr, "robo_baixa", f"proposta {proposta_id}", True, 1 if r["ok"] else 0,
                {"proposta_id": proposta_id, "resultado": r})
        return r


@app.post("/baixa/decidir")
def decidir(p: PedidoDecisao):
    pergunta = f"{'aprovar' if p.aprovar else 'rejeitar'} proposta {p.proposta_id}"
    with conexao_como(p.usuario, p.token, "baixa_decidir", pergunta) as con:
        perfil = repo.perfil(con)
        try:
            r = con.execute("UPDATE app.propostas_baixa SET status=%s WHERE id=%s AND status='pendente' "
                            "RETURNING id, status, decidido_por",
                            ("aprovada" if p.aprovar else "rejeitada", p.proposta_id)).fetchone()
        except Negado as e:
            negar(con, "baixa_decidir", pergunta, {"perfil": perfil, "erro": str(e).strip()},
                  f"Negado pelo banco: {str(e).strip()}")
        if not r:
            raise HTTPException(404, "Proposta não encontrada, já decidida ou de outra unidade")
        auditar(con, "baixa_decidir", pergunta, True, 1, {"perfil": perfil, "proposta": r})
    execucao = executar_baixa(p.proposta_id) if p.aprovar else None
    return {"usuario": p.usuario, "perfil": perfil, "proposta": r, "execucao": execucao}


@app.post("/auditoria")
def auditoria(p: PedidoAuditoria):
    with conexao_como(p.usuario, p.token, "auditoria_ler") as con:
        try:
            rows = con.execute("""SELECT id, quando, usuario_sessao, usuario_efetivo, acao, pergunta, permitido,
                                  linhas, detalhe FROM audit.registros ORDER BY id DESC LIMIT %s""",
                               (min(p.limite, 500),)).fetchall()
        except Negado as e:
            negar(con, "auditoria_ler", None, {"erro": str(e).strip()}, "Somente auditor pode ler a auditoria")
        auditar(con, "auditoria_ler", None, True, len(rows), {})
        return {"usuario": p.usuario, "registros": rows}
