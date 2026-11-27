"""
Carrega a base de conhecimento (ia/base_conhecimento/*.md) no banco, com embeddings.
  python -m ia.rag_ingest
Cada seção "## título" vira um trecho. Usa a conta rag_carga (só mexe em app.rag_chunks).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from ia.llm import LLMIndisponivel, embed  # noqa: E402
from ia.rag import _vetor  # noqa: E402
from worker.db import conexao_rag  # noqa: E402

PASTA = pathlib.Path(__file__).parent / "base_conhecimento"


def trechos(arq: pathlib.Path):
    titulo, corpo = None, []
    for linha in arq.read_text(encoding="utf-8").splitlines():
        if linha.startswith("## "):
            if titulo and corpo:
                yield titulo, "\n".join(corpo).strip()
            titulo, corpo = linha[3:].strip(), []
        elif titulo:
            corpo.append(linha)
    if titulo and corpo:
        yield titulo, "\n".join(corpo).strip()


def main():
    total, sem_vetor = 0, 0
    with conexao_rag() as con:
        for arq in sorted(PASTA.glob("*.md")):
            con.execute("DELETE FROM app.rag_chunks WHERE fonte = %s", (arq.name,))
            for titulo, texto in trechos(arq):
                try:
                    v = _vetor(embed(f"{titulo}\n{texto}"))
                except LLMIndisponivel:
                    v, sem_vetor = None, sem_vetor + 1
                con.execute("INSERT INTO app.rag_chunks(fonte, titulo, trecho, embedding) VALUES (%s,%s,%s,%s::vector)",
                            (arq.name, titulo, texto, v))
                total += 1
    print(f"{total} trechos carregados ({total - sem_vetor} com embedding, {sem_vetor} só busca textual)")


if __name__ == "__main__":
    main()
