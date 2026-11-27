"""
Acesso ao banco.

Regra de ouro da integração IA x Banco:
  a IA (conta ia_agente, NOINHERIT) não tem permissão própria nenhuma.
  Para cada pedido ela faz SET ROLE <usuário que pediu> e passa a ter
  EXATAMENTE as permissões dele - nem mais, nem menos. Quem barra é o banco.
"""
import hashlib
import json
import re
from contextlib import contextmanager

import psycopg
from psycopg import errors, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from worker import config

ROLE_RE = re.compile(r"^[a-z_][a-z0-9_]{0,40}$")
Negado = errors.InsufficientPrivilege


class SemPermissao(Exception):
    pass


def _conectar(usuario: str, senha_env: str, app: str):
    return psycopg.connect(host=config.DB_HOST, port=config.DB_PORT, dbname=config.DB_NAME,
                           user=usuario, password=config.env(senha_env), autocommit=True,
                           row_factory=dict_row, application_name=app)


def esperar_banco(conectar, segundos: int = 300):
    """Na 1ª subida o banco leva alguns minutos criando as tabelas e a carga de volume."""
    import time
    fim = time.time() + segundos
    while True:
        try:
            return conectar()
        except psycopg.OperationalError:
            if time.time() > fim:
                raise
            print("Banco ainda iniciando (criando tabelas e carga de volume)... aguardando")
            time.sleep(10)


def hash_doc(doc: str) -> str:
    return hashlib.sha256("".join(c for c in doc if c.isdigit()).encode()).hexdigest()


def mascarar_texto(t: str | None) -> str | None:
    """Tira CPF/CNS em claro do texto antes de gravar na auditoria."""
    if t is None:
        return None
    return re.sub(r"\d[\d.\-\s]{9,18}\d", lambda m: "[DOC:" + hash_doc(m.group(0))[:10] + "]", t)


def auditar(con, acao: str, pergunta: str | None, permitido: bool, linhas: int | None, detalhe: dict):
    # usuario_sessao/usuario_efetivo/quando são preenchidos pelo BANCO (trigger)
    con.execute("INSERT INTO audit.registros(acao, pergunta, permitido, linhas, detalhe) VALUES (%s,%s,%s,%s,%s)",
                (acao, mascarar_texto(pergunta), permitido, linhas, Jsonb(json.loads(json.dumps(detalhe, default=str)))))


@contextmanager
def conexao_como(usuario: str, token: str | None, acao: str = "conexao", pergunta: str | None = None):
    """Confere o token do usuário e só então assume o papel dele (SET ROLE).

    Sem token válido não há SET ROLE: o pedido é negado e a tentativa fica na
    auditoria. Isso fecha o escalonamento de privilégio por personificação
    (alguém informar --usuario u_carla sem ser a farmacêutica).
    """
    con = _conectar("ia_agente", "IA_AGENTE_PASSWORD", "ia_agente")
    try:
        try:
            if not ROLE_RE.match(usuario or ""):
                raise errors.InvalidParameterValue("nome de usuário inválido")
            ok = con.execute("SELECT auth.autenticar(%s, %s) AS ok", (usuario, token or "")).fetchone()["ok"]
            if not ok:
                raise errors.InsufficientPrivilege("token ausente ou inválido")
            con.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(usuario)))
        except (errors.InsufficientPrivilege, errors.InvalidParameterValue, errors.UndefinedObject) as e:
            # a própria tentativa negada é auditada (em nome do ia_agente)
            auditar(con, acao, pergunta, False, 0,
                    {"motivo": "usuario_nao_autenticado", "usuario_alegado": usuario, "erro": str(e).strip()})
            raise SemPermissao(f"Usuário '{usuario}' não autenticado") from e
        yield con
    finally:
        con.close()


@contextmanager
def conexao_robo():
    con = _conectar("robo_extrator", "ROBO_PASSWORD", "robo_extrator")
    try:
        yield con
    finally:
        con.close()


@contextmanager
def conexao_rag():
    con = esperar_banco(lambda: _conectar("rag_carga", "RAG_PASSWORD", "rag_carga"))
    try:
        yield con
    finally:
        con.close()
