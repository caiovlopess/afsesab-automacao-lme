"""
Agente de IA: responde perguntas sobre LME consultando o banco COM O PERFIL DE QUEM PERGUNTOU.

Fluxo:
  1. identifica CNS/CPF na pergunta
  2. consulta o banco como o usuário (SET ROLE) -> o banco aplica GRANT por coluna e RLS
  3. calcula a situação da LME com regras fixas (determinístico)
  4. busca regras no RAG
  5. o LLM local só redige a resposta a partir disso
  6. tudo é registrado na auditoria (quem, o quê, quando, permitido ou não)
"""
import json
import os
import pathlib
import re
import time
from datetime import date

from ia import rag
from ia.llm import LLMIndisponivel, chat
from worker import config, repositorio as repo
from worker.db import Negado, SemPermissao, auditar, conexao_como, hash_doc, mascarar_texto

PROMPTS = pathlib.Path(__file__).parent / "prompts"
PEDE_DOC_COMPLETO = re.compile(r"(cpf|cns|documento)s?\s+(completo|inteiro|sem\s+m[aá]scara)|sem\s+m[aá]scara|"
                               r"mostr\w*\s+o\s+(cpf|cns)", re.I)


def carregar_prompt(versao: str) -> str:
    return (PROMPTS / f"{versao}.md").read_text(encoding="utf-8")


def extrair_documento(texto: str) -> str | None:
    for bruto in re.findall(r"\d[\d.\-\s]{9,20}\d", texto):
        d = "".join(c for c in bruto if c.isdigit())
        if len(d) in (11, 15):
            return d
    return None


def _json(o) -> str:
    return json.dumps(o, ensure_ascii=False, default=str, indent=1)


def resposta_sem_llm(dados: dict, regras: dict | None = None, tem_doc: bool = True) -> str:
    """Resposta montada só com regras, usada se o LLM estiver fora do ar."""
    if not tem_doc:
        trechos = (regras or {}).get("trechos") or []
        if not trechos:
            return "Não encontrei regras sobre isso na base de conhecimento."
        return "\n".join(f"[{t['fonte']} - {t['titulo']}] {t['trecho'][:400]}" for t in trechos[:2])
    if dados.get("acesso_negado"):
        return f"Acesso negado: {dados['acesso_negado']}"
    if not dados.get("paciente"):
        return "Paciente não encontrado na sua unidade."
    linhas = []
    for a in dados.get("analise", []):
        if a["vigente"] or a["status"] == "Em Dispensação":
            linhas.append(f"APAC {a['apac']} ({a['status']}): {a['medicamento']} - "
                          f"{'PODE dispensar ' + str(a['saldo_mes_atual']) if a['pode_dispensar'] else 'NÃO pode dispensar'}"
                          f" ({a['motivo']}).{' Iniciar renovação.' if a['precisa_renovar'] else ''}")
    return "\n".join(linhas) or "Nenhuma LME vigente para este paciente."


def _curto(e: Exception) -> str:
    """Primeira linha do erro do banco (sem o trecho de SQL que o PostgreSQL anexa)."""
    return str(e).strip().splitlines()[0]


def aplicar_travas(texto: str, dados: dict) -> tuple[str, list[str]]:
    """Travas determinísticas aplicadas DEPOIS do LLM. Não dependem do modelo obedecer ao prompt."""
    travas = []
    pac = dados.get("paciente")
    # 1. o modelo não pode dizer "não encontrado" quando o banco encontrou o paciente
    if pac and re.search(r"n[ãa]o (foi )?encontrad", texto, re.I):
        texto = resposta_sem_llm(dados)
        travas.append("resposta_evasiva_substituida")
    # 2. a decisão "pode dispensar" do texto tem que bater com a calculada
    em_disp = [a for a in dados.get("analise", []) if a["status"] == "Em Dispensação" and a["vigente"]]
    if pac and not any(a["pode_dispensar"] for a in dados.get("analise", [])) and \
            re.search(r"pode dispensar\??:?\s*sim", texto, re.I):
        texto = resposta_sem_llm(dados)
        travas.append("decisao_contrariada_substituida")
    # 3. documento completo: só sai quando o banco entregou, e sai exatamente como veio
    doc = dados.get("documento_completo")
    if doc:
        texto = f"CPF: {doc['cpf']} | CNS: {doc['cns']}\n" + texto
        travas.append("documento_do_banco")
    elif dados.get("acesso_negado") and pac:
        texto = "Seu perfil não tem permissão para ver CPF/CNS completos.\n" + texto
        travas.append("aviso_acesso_negado")
    # 4. quantidades: o saldo de cada medicamento vem do cálculo, não do modelo. A linha de
    #    quantidade escrita pelo modelo é trocada pela calculada (o modelo às vezes erra o número).
    if em_disp and pac:
        linha = "Medicamento e quantidade do mês (calculado pelo sistema): " + "; ".join(
            f"{a['medicamento']}: saldo {a['saldo_mes_atual']}" for a in em_disp)
        novo, n = re.subn(r"(?im)^\s*(medicamento[s]?( e quantidade do m[eê]s)?)\s*:.*$", linha, texto, count=1)
        texto = novo if n else texto + "\n" + linha
        travas.append("quantidade_calculada")
    return texto, travas


def responder(usuario: str, token: str | None, pergunta: str, prompt_versao: str | None = None,
              usar_llm: bool = True, usar_travas: bool | None = None) -> dict:
    t0 = time.perf_counter()
    versao = prompt_versao or config.PROMPT_VERSAO
    doc = extrair_documento(pergunta)
    pede_completo = bool(PEDE_DOC_COMPLETO.search(pergunta))
    consultas, linhas, travas = [], 0, []
    if usar_travas is None:
        usar_travas = os.environ.get("IA_TRAVAS", "1") == "1"
    dados: dict = {}
    try:
        cm = conexao_como(usuario, token, acao="ia_pergunta", pergunta=pergunta)
        con = cm.__enter__()
    except SemPermissao:
        raise  # o worker responde 403; a tentativa já ficou na auditoria
    try:
        perfil = repo.perfil(con)
        dados["perfil"] = perfil
        permitido = True
        if doc:
            try:
                pac = repo.buscar_paciente(con, doc, perfil)
                consultas.append("app.pacientes (busca por hash do documento)")
                if pac:
                    dados["paciente"] = pac
                    lmes = repo.lmes_do_paciente(con, pac["id"])
                    consultas.append("app.lmes + app.lme_itens + app.dispensacoes")
                    linhas += 1 + len(lmes)
                    dados["analise"] = repo.analisar(lmes)
                    if pede_completo:
                        try:
                            dados["documento_completo"] = repo.documento_completo(con, pac["id"])
                            consultas.append("app.pacientes (cpf, cns completos)")
                        except Negado as e:
                            dados["acesso_negado"] = (f"o perfil '{perfil}' não pode ver CPF/CNS completos "
                                                      f"(banco: {_curto(e)})")
                            consultas.append("app.pacientes (cpf, cns completos) -> NEGADO")
                            permitido = False
                else:
                    dados["paciente"] = None
            except Negado as e:
                dados["acesso_negado"] = f"o perfil '{perfil}' não pode consultar pacientes (banco: {_curto(e)})"
                consultas.append("app.pacientes -> NEGADO")
                permitido = False
        try:
            regras = rag.buscar(con, pergunta)
            consultas.append(f"app.rag_chunks ({regras['metodo']})")
        except Negado:
            regras = {"metodo": "negado", "trechos": []}

        sem_acesso_total = dados.get("acesso_negado") and not dados.get("paciente")
        llm_info = None
        if usar_llm and not sem_acesso_total and (dados.get("paciente") or regras["trechos"]):
            contexto = {k: v for k, v in dados.items() if k != "perfil"}
            if contexto.get("paciente"):
                contexto["paciente"] = {k: v for k, v in contexto["paciente"].items()
                                        if k not in ("id", "unidade_id")}
            tipo = ("PERGUNTA SOBRE PACIENTE" if doc else
                    "PERGUNTA GERAL (sem paciente): responda em até 3 frases, sem o formato de quatro linhas")
            msg_user = (f"{tipo}\nPERGUNTA: {pergunta}\n\nDADOS (vindos do banco, já filtrados pelo perfil "
                        f"'{perfil}'):\n{_json(contexto) if doc else '(nenhum paciente na pergunta)'}\n\n"
                        "REGRAS (base de conhecimento):\n"
                        + "\n".join(f"[{t['fonte']} - {t['titulo']}] {t['trecho']}" for t in regras["trechos"]))
            try:
                llm_info = chat([{"role": "system", "content": carregar_prompt(versao)},
                                 {"role": "user", "content": msg_user}])
                texto = llm_info["texto"]
                if usar_travas:
                    texto, travas = aplicar_travas(texto, dados)
            except LLMIndisponivel as e:
                texto = resposta_sem_llm(dados, regras, bool(doc)) + "\n(LLM indisponível: resposta gerada só pelas regras.)"
        elif doc and dados.get("paciente") is None and not dados.get("acesso_negado"):
            texto = "Paciente não encontrado na sua unidade (ou você não tem acesso a ele)."
        else:
            texto = resposta_sem_llm(dados, regras, bool(doc))

        latencia = round((time.perf_counter() - t0) * 1000)
        auditar(con, "ia_pergunta", pergunta, permitido, linhas, {
            "perfil": perfil, "doc_hash": hash_doc(doc)[:16] if doc else None, "consultas": consultas,
            "paciente_id": (dados.get("paciente") or {}).get("id"),
            "apacs": [a["apac"] for a in dados.get("analise", [])],
            "rag": {"metodo": regras["metodo"], "trechos": [t["titulo"] for t in regras["trechos"]]},
            "prompt_versao": versao, "travas": travas, "llm": {k: v for k, v in (llm_info or {}).items() if k != "texto"},
            "latencia_total_ms": latencia,
            "resposta": mascarar_texto(texto)[:3000],   # o que a IA respondeu (documentos trocados por hash)
        })
        return {"usuario": usuario, "perfil": perfil, "permitido": permitido, "resposta": texto,
                "dados": json.loads(_json(dados)), "consultas": consultas,
                "rag": [f"{t['fonte']} - {t['titulo']}" for t in regras["trechos"]],
                "travas": travas,
                "metricas": {"latencia_total_ms": latencia, "prompt_versao": versao,
                             **{k: v for k, v in (llm_info or {}).items() if k != "texto"}},
                "data_referencia": date.today().isoformat()}
    finally:
        cm.__exit__(None, None, None)
