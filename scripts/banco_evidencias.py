"""
Gera evidências do banco para o relatório:

  python scripts/banco_evidencias.py volume   -> contagem de linhas por tabela
  python scripts/banco_evidencias.py lentas   -> 3 consultas lentas: plano ANTES e DEPOIS do índice
  python scripts/banco_evidencias.py lentas --resetar  -> remove os índices e mede de novo

Saída em evidencias/ . Usa o usuário administrador do .env (ferramenta de DBA).
"""
import argparse
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from worker import config  # noqa: E402
from worker.config import carregar_env  # noqa: E402

carregar_env()
import psycopg  # noqa: E402

SAIDA = config.EVIDENCIAS

CNS_EXEMPLO = "700000000104729"

CONSULTAS = [
    {
        "id": "q1_busca_paciente_por_cns",
        "titulo": "Busca de paciente por CNS (toda consulta do atendente começa aqui)",
        "sql": f"""
SELECT p.id, p.nome, p.cns_mascarado
FROM app.pacientes p
WHERE p.cns_hash = encode(sha256('{CNS_EXEMPLO}'::bytea), 'hex')""",
        "indices": [
            "CREATE INDEX IF NOT EXISTS pacientes_cns_hash_idx ON app.pacientes (cns_hash)",
            "CREATE INDEX IF NOT EXISTS pacientes_cpf_hash_idx ON app.pacientes (cpf_hash)",
        ],
        "sql_depois": None,
    },
    {
        "id": "q2_historico_dispensacao_paciente",
        "titulo": "Histórico de dispensações de um paciente (mostrado em cada consulta)",
        "sql": """
SELECT l.apac, m.descricao, d.mes_ref, d.quantidade, d.dispensado_em
FROM app.lmes l
JOIN app.lme_itens i    ON i.lme_id = l.id
JOIN app.medicamentos m ON m.id = i.medicamento_id
JOIN app.dispensacoes d ON d.lme_item_id = i.id
WHERE l.paciente_id = 4242
ORDER BY d.dispensado_em DESC""",
        "indices": [
            "CREATE INDEX IF NOT EXISTS dispensacoes_item_data_idx ON app.dispensacoes (lme_item_id, dispensado_em)",
        ],
        "sql_depois": None,
    },
    {
        "id": "q3_busca_paciente_por_nome",
        "titulo": "Busca de paciente por parte do nome (campo 'Nome do Paciente' da tela)",
        "sql": """
SELECT p.id, p.nome, p.data_nasc
FROM app.pacientes p
WHERE p.nome ILIKE '%CAMILA CARVALHO VIEIRA%'""",
        "indices": [
            "CREATE EXTENSION IF NOT EXISTS pg_trgm",
            "CREATE INDEX IF NOT EXISTS pacientes_nome_trgm_idx ON app.pacientes USING gin (nome gin_trgm_ops)",
        ],
        "sql_depois": None,
    },
]

INDICES_PARA_RESETAR = [
    "pacientes_cns_hash_idx", "pacientes_cpf_hash_idx",
    "dispensacoes_item_data_idx", "pacientes_nome_trgm_idx",
]


def conectar():
    return psycopg.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "5432")),
        dbname=os.environ.get("DB_NAME", "farmacia"),
        user=os.environ["PG_ADMIN_USER"],
        password=os.environ["PG_ADMIN_PASSWORD"],
        autocommit=True,
    )


def explicar(cur, sql, repeticoes: int = 7):
    """Aquece o cache, roda EXPLAIN ANALYZE várias vezes e usa a MEDIANA do tempo."""
    cur.execute(sql)
    cur.fetchall()
    tempos, plano = [], ""
    for _ in range(repeticoes):
        cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql)
        plano = "\n".join(r[0] for r in cur.fetchall())
        tempos.append(float(re.search(r"Execution Time: ([\d.]+) ms", plano).group(1)))
    tempos.sort()
    return plano + f"\n-- tempos das {repeticoes} execuções (ms): {tempos}", tempos[len(tempos) // 2]


def cmd_volume():
    SAIDA.mkdir(exist_ok=True)
    tabelas = ["app.pacientes", "app.lmes", "app.lme_itens", "app.dispensacoes",
               "app.medicamentos", "app.propostas_baixa", "app.rag_chunks", "audit.registros"]
    linhas = ["# Volume da base (dados 100% fictícios)", "", "| Tabela | Linhas |", "|---|---:|"]
    total = 0
    with conectar() as con, con.cursor() as cur:
        for t in tabelas:
            cur.execute(f"SELECT count(*) FROM {t}")
            n = cur.fetchone()[0]
            total += n
            linhas.append(f"| {t} | {n:,} |".replace(",", "."))
        cur.execute("SELECT pg_size_pretty(pg_database_size('farmacia'))")
        tamanho = cur.fetchone()[0]
    linhas += [f"| **Total** | **{total:,}** |".replace(",", "."), "", f"Tamanho do banco: {tamanho}"]
    texto = "\n".join(linhas)
    (SAIDA / "volume.md").write_text(texto, encoding="utf-8")
    print(texto)


def cmd_lentas(resetar: bool):
    pasta = SAIDA / "planos"
    pasta.mkdir(parents=True, exist_ok=True)
    resumo = ["# Consultas lentas: antes e depois da otimização", "",
              "| Consulta | Antes (ms, mediana de 7) | Depois (ms, mediana de 7) | Ganho |", "|---|---:|---:|---:|"]
    with conectar() as con, con.cursor() as cur:
        if resetar:
            for idx in INDICES_PARA_RESETAR:
                cur.execute(f"DROP INDEX IF EXISTS app.{idx}")
            cur.execute("ANALYZE")
        for q in CONSULTAS:
            plano_antes, t_antes = explicar(cur, q["sql"])
            for ddl in q["indices"]:
                cur.execute(ddl)
            cur.execute("ANALYZE")
            plano_depois, t_depois = explicar(cur, q["sql_depois"] or q["sql"])
            (pasta / f"{q['id']}_antes.txt").write_text(
                f"-- {q['titulo']}\n{q['sql'].strip()}\n\n{plano_antes}\n", encoding="utf-8")
            (pasta / f"{q['id']}_depois.txt").write_text(
                f"-- {q['titulo']}\n" + "\n".join(q["indices"]) + "\n\n"
                + (q["sql_depois"] or q["sql"]).strip() + f"\n\n{plano_depois}\n", encoding="utf-8")
            ganho = t_antes / t_depois if t_depois > 0 else float("inf")
            resumo.append(f"| {q['titulo']} | {t_antes:.2f} | {t_depois:.2f} | {ganho:.0f}x |")
            print(f"{q['id']}: {t_antes:.2f} ms -> {t_depois:.2f} ms ({ganho:.0f}x)")
    (SAIDA / "consultas_lentas.md").write_text("\n".join(resumo) + "\n\nPlanos completos em evidencias/planos/\n",
                                               encoding="utf-8")
    print("Planos salvos em", pasta)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["volume", "lentas"])
    ap.add_argument("--resetar", action="store_true", help="remove os índices antes (para medir de novo)")
    a = ap.parse_args()
    if a.comando == "volume":
        cmd_volume()
    else:
        cmd_lentas(a.resetar)
