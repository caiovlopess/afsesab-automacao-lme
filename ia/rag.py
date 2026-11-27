"""
RAG: busca trechos da base de conhecimento (regras do CEAF / POP da farmácia)
guardada no próprio PostgreSQL (pgvector). Se o modelo de embeddings não
estiver disponível, cai para busca textual (full-text search em português).
A busca roda na conexão do usuário (precisa de GRANT em app.rag_chunks).
"""
import re

from ia.llm import LLMIndisponivel, embed

STOP = {"que", "qual", "quais", "para", "com", "uma", "como", "quando", "onde", "dos", "das", "pelo", "pela",
        "esta", "está", "isso", "ser", "tem", "pode", "posso", "paciente", "por", "sobre"}


def _vetor(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def buscar(con, pergunta: str, k: int = 3) -> dict:
    try:
        v = _vetor(embed(pergunta))
        rows = con.execute("""
            SELECT fonte, titulo, trecho, round((1 - (embedding <=> %s::vector))::numeric, 3) AS similaridade
            FROM app.rag_chunks WHERE embedding IS NOT NULL
            ORDER BY embedding <=> %s::vector LIMIT %s""", (v, v, k)).fetchall()
        if rows:
            return {"metodo": "vetorial", "trechos": rows}
    except LLMIndisponivel:
        pass
    palavras = [w for w in re.findall(r"[a-zà-ú]{3,}", pergunta.lower()) if w not in STOP]
    if not palavras:
        return {"metodo": "nenhum", "trechos": []}
    consulta = " | ".join(palavras)
    rows = con.execute("""
        SELECT fonte, titulo, trecho, round(ts_rank(tsv, q)::numeric, 3) AS similaridade
        FROM app.rag_chunks, to_tsquery('portuguese', %s) q
        WHERE tsv @@ q ORDER BY ts_rank(tsv, q) DESC LIMIT %s""", (consulta, k)).fetchall()
    return {"metodo": "textual", "trechos": rows}
