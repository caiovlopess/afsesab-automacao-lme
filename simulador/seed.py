"""Cria o banco SQLite do simulador com pacientes 100% FICTÍCIOS."""
import random
import sqlite3
from datetime import date, timedelta

MEDS = [
    "RISPERIDONA 1,0 MG/ML SOLUÇÃO ORAL (POR FRASCO DE 30 ML)",
    "OLANZAPINA 10 MG (POR COMPRIMIDO)",
    "QUETIAPINA 25 MG (POR COMPRIMIDO)",
    "LEVETIRACETAM 250 MG (POR COMPRIMIDO)",
    "METOTREXATO 2,5 MG (POR COMPRIMIDO)",
    "DONEPEZILA 10 MG (POR COMPRIMIDO)",
    "SEVELAMER 800 MG (POR COMPRIMIDO)",
    "TACROLIMO 1 MG (POR CÁPSULA)",
]
CIDS = ["F840", "F200", "G400", "M058", "G309", "N180", "F311"]
NOMES = ["JOSE", "MARIA", "ANA", "JOAO", "ANTONIO", "FRANCISCA", "CARLOS", "PAULO", "LUCAS", "JULIANA",
         "PEDRO", "ADRIANA", "MARCOS", "RAFAEL", "LUIZA", "GABRIEL", "BEATRIZ", "MATEUS", "LARISSA", "IGOR"]
MAES = ["MARIA", "JOSEFA", "RITA", "LUCIA", "TEREZA", "RAIMUNDA", "CLARA", "SONIA", "VERA", "HELENA"]
SOBRENOMES = ["SILVA", "SANTOS", "OLIVEIRA", "SOUZA", "LIMA", "PEREIRA", "COSTA", "ALMEIDA", "CARVALHO",
              "ARAUJO", "RIBEIRO", "BARBOSA", "ROCHA", "DIAS", "MOREIRA", "MENDES", "FREITAS", "REIS"]
ESTAB = "FARMÁCIA REGIONAL A (FICTÍCIA)"

SCHEMA = """
CREATE TABLE IF NOT EXISTS pacientes (id INTEGER PRIMARY KEY, nome TEXT, cpf TEXT, cns TEXT, data_nasc TEXT, nome_mae TEXT);
CREATE TABLE IF NOT EXISTS lmes (id INTEGER PRIMARY KEY, paciente_id INT, cid TEXT, apac TEXT, estabelecimento TEXT,
    cnes TEXT, vig_inicio TEXT, vig_fim TEXT, versao TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS lme_itens (id INTEGER PRIMARY KEY, lme_id INT, medicamento TEXT, qtd_mes1 INT, qtd_mes2 INT,
    qtd_mes3 INT, lote TEXT, lote_venc TEXT, estoque INT);
CREATE TABLE IF NOT EXISTS dispensacoes (id INTEGER PRIMARY KEY, lme_item_id INT, mes INT, quantidade INT, data TEXT,
    operador TEXT, lote TEXT);
"""


def inicio_mes(d: date, voltar: int) -> date:
    total = d.year * 12 + (d.month - 1) - voltar
    return date(total // 12, total % 12 + 1, 1)


def fim_vigencia(ini: date) -> date:
    return inicio_mes(ini, -3) - timedelta(days=1)


def criar_e_popular(caminho: str) -> None:
    con = sqlite3.connect(caminho)
    con.executescript(SCHEMA)
    if con.execute("SELECT count(*) FROM pacientes").fetchone()[0]:
        con.close()
        return
    rnd = random.Random(2026)
    hoje = date.today()
    apac_seq = [2926300000000]

    def nova_apac():
        apac_seq[0] += rnd.randint(1000, 99999)
        return str(apac_seq[0])

    def add_lme(pid, voltar_meses, status, meds, dispensados_ate=0, qtd=None):
        ini = inicio_mes(hoje, voltar_meses)
        cur = con.execute(
            "INSERT INTO lmes(paciente_id,cid,apac,estabelecimento,cnes,vig_inicio,vig_fim,versao,status) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (pid, rnd.choice(CIDS), nova_apac(), ESTAB, "9000001", ini.isoformat(), fim_vigencia(ini).isoformat(),
             f"{rnd.randint(1, 2)}/{rnd.randint(4, 6)}.0", status))
        lme_id = cur.lastrowid
        for med in meds:
            q = qtd or rnd.randint(1, 4)
            lote = str(rnd.randint(50000000, 50099999))
            venc = date(hoje.year + 2, rnd.randint(1, 12), 28).isoformat()
            it = con.execute("INSERT INTO lme_itens(lme_id,medicamento,qtd_mes1,qtd_mes2,qtd_mes3,lote,lote_venc,estoque) "
                             "VALUES (?,?,?,?,?,?,?,?)", (lme_id, med, q, q, q, lote, venc, rnd.randint(40, 200)))
            for m in range(1, dispensados_ate + 1):
                d = min(inicio_mes(ini, -(m - 1)) + timedelta(days=rnd.randint(3, 15)), hoje)
                con.execute("INSERT INTO dispensacoes(lme_item_id,mes,quantidade,data,operador,lote) VALUES (?,?,?,?,?,?)",
                            (it.lastrowid, m, q, d.isoformat(), "operador_ficticio", lote))
        return lme_id

    def add_pac(nome, cpf, cns, nasc, mae):
        return con.execute("INSERT INTO pacientes(nome,cpf,cns,data_nasc,nome_mae) VALUES (?,?,?,?,?)",
                           (nome, cpf, cns, nasc, mae)).lastrowid

    # ---- Pacientes de demonstração (casos de teste conhecidos) ----
    # 1: LME vigente, mês 2, mês 1 já dispensado -> PODE dispensar o mês atual
    p = add_pac("PACIENTE DEMONSTRACAO UM", "90000000001", "898000000000001", "2015-03-10", "MAE FICTICIA UM")
    add_lme(p, 1, "Em Dispensação", [MEDS[0]], dispensados_ate=1, qtd=2)
    add_lme(p, 4, "LME Encerrado", [MEDS[0]], dispensados_ate=3, qtd=2)
    add_lme(p, 7, "LME Encerrado", [MEDS[0]], dispensados_ate=3, qtd=2)
    # 2: LME no 3º mês, mês atual JÁ dispensado -> nada a dispensar, precisa renovar
    p = add_pac("PACIENTE DEMONSTRACAO DOIS", "90000000002", "898000000000002", "1980-07-21", "MAE FICTICIA DOIS")
    add_lme(p, 2, "Em Dispensação", [MEDS[1]], dispensados_ate=3, qtd=3)
    # 3: LME aguardando avaliação -> NÃO pode dispensar
    p = add_pac("PACIENTE DEMONSTRACAO TRES", "90000000003", "898000000000003", "1972-01-05", "MAE FICTICIA TRES")
    add_lme(p, 0, "Aguardando Avaliação", [MEDS[3]])
    # 4: LME com 2 medicamentos, 1º mês
    p = add_pac("PACIENTE DEMONSTRACAO QUATRO", "90000000004", "898000000000004", "1955-11-30", "MAE FICTICIA QUATRO")
    add_lme(p, 0, "Em Dispensação", [MEDS[4], MEDS[6]])
    # 5: só LME encerrada (vencida) -> precisa de nova LME
    p = add_pac("PACIENTE DEMONSTRACAO CINCO", "90000000005", "898000000000005", "1990-09-09", "MAE FICTICIA CINCO")
    add_lme(p, 5, "LME Encerrado", [MEDS[5]], dispensados_ate=3)

    # ---- Demais pacientes aleatórios ----
    for i in range(6, 61):
        nome = f"{rnd.choice(NOMES)} {rnd.choice(SOBRENOMES)} {rnd.choice(SOBRENOMES)}"
        mae = f"{rnd.choice(MAES)} {rnd.choice(SOBRENOMES)} {rnd.choice(SOBRENOMES)}"
        nasc = date(rnd.randint(1940, 2018), rnd.randint(1, 12), rnd.randint(1, 28)).isoformat()
        p = add_pac(nome, f"9{i:010d}", f"8980000000{i:05d}", nasc, mae)
        voltar = rnd.randint(0, 2)
        add_lme(p, voltar, rnd.choice(["Em Dispensação"] * 4 + ["Aguardando Avaliação", "Devolvida"]),
                rnd.sample(MEDS, rnd.choice([1, 1, 1, 2])), dispensados_ate=rnd.randint(0, voltar))
        add_lme(p, voltar + 3, "LME Encerrado", [rnd.choice(MEDS)], dispensados_ate=3)
    con.commit()
    con.close()
