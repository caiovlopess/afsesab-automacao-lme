"""
Gera o dataset do fine-tuning (100% sintético/fictício).

Tarefa: ler o TEXTO de uma tela/recibo de LME (como o robô captura) e devolver um JSON
padronizado. É a parte mais frágil da automação: cada tela/PDF muda um pouco o layout.

  python -m ia.finetune.gerar_dados --treino 400 --teste 60
Saída: ia/finetune/dados/treino.jsonl e teste.jsonl  ({"texto": ..., "saida": {...}})
"""
import argparse
import json
import pathlib
import random
from datetime import date, timedelta

PASTA = pathlib.Path(__file__).parent / "dados"
MEDS = ["RISPERIDONA 1,0 MG/ML SOLUÇÃO ORAL (POR FRASCO DE 30 ML)", "OLANZAPINA 10 MG (POR COMPRIMIDO)",
        "QUETIAPINA 25 MG (POR COMPRIMIDO)", "CLOZAPINA 100 MG (POR COMPRIMIDO)",
        "LEVETIRACETAM 250 MG (POR COMPRIMIDO)", "ADALIMUMABE 40 MG INJETÁVEL (POR SERINGA)",
        "METOTREXATO 2,5 MG (POR COMPRIMIDO)", "MICOFENOLATO DE MOFETILA 500 MG (POR COMPRIMIDO)",
        "TACROLIMO 1 MG (POR CÁPSULA)", "DONEPEZILA 10 MG (POR COMPRIMIDO)", "SEVELAMER 800 MG (POR COMPRIMIDO)",
        "RIVASTIGMINA 9 MG ADESIVO TRANSDÉRMICO", "ALFAEPOETINA 4.000 UI INJETÁVEL (POR FRASCO-AMPOLA)"]
STATUS = ["Em Dispensação", "LME Encerrado", "Aguardando Avaliação", "Devolvida", "Indeferida"]
NOMES = ["ANA", "JOAO", "MARIA", "PEDRO", "LUCAS", "CLARA", "IGOR", "RITA", "HUGO", "BEATRIZ"]
SOBR = ["SILVA", "SANTOS", "LIMA", "COSTA", "ROCHA", "DIAS", "REIS", "MENDES", "BRITO", "VIEIRA"]

INSTRUCAO = ("Extraia os dados da LME do texto abaixo e responda SOMENTE com um JSON com as chaves: "
             "apac, vig_inicio (AAAA-MM-DD), vig_fim (AAAA-MM-DD), status, medicamento, "
             "autorizado_mes (lista de 3 inteiros), dispensado_mes (lista de 3 inteiros).")


def br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def exemplo(rnd: random.Random) -> dict:
    ini = date(rnd.choice([2025, 2026, 2027]), rnd.randint(1, 12), 1)
    fim_mes = date(ini.year + (ini.month + 2) // 12, (ini.month + 2) % 12 + 1, 1)
    fim = fim_mes - timedelta(days=1)
    q = rnd.randint(1, 8)
    aut = [q, q, q] if rnd.random() < .8 else [rnd.randint(1, 8) for _ in range(3)]
    n_disp = rnd.randint(0, 3)
    disp = [aut[i] if i < n_disp else 0 for i in range(3)]
    if n_disp and rnd.random() < .2:
        disp[n_disp - 1] = max(1, aut[n_disp - 1] - 1)
    saida = {"apac": str(rnd.randint(2926000000000, 2926999999999)), "vig_inicio": ini.isoformat(),
             "vig_fim": fim.isoformat(), "status": rnd.choice(STATUS), "medicamento": rnd.choice(MEDS),
             "autorizado_mes": aut, "dispensado_mes": disp}
    nome = f"{rnd.choice(NOMES)} {rnd.choice(SOBR)} {rnd.choice(SOBR)}"
    cns = "898" + "".join(str(rnd.randint(0, 9)) for _ in range(12))
    lote = str(rnd.randint(50000000, 50099999))
    venc = br(date(ini.year + 2, rnd.randint(1, 12), 28))
    datas = [br(ini + timedelta(days=30 * i + rnd.randint(2, 20))) for i in range(3)]
    sep = rnd.choice(["\t", " ", "  ", " | "])
    estilo = rnd.choice(["rme", "dispensar", "linha"])
    if estilo == "rme":
        partes = ["COMPONENTE ESPECIALIZADO DA ASSISTÊNCIA FARMACÊUTICA", "RECIBO DE DISPENSAÇÃO DE MEDICAMENTO",
                  f"Número da APAC: {saida['apac']}{sep}Vigência: {br(ini)} a {br(fim)}",
                  "IDENTIFICAÇÃO DO PACIENTE", f"Nome do Paciente: {nome}{sep}CNS: {cns}",
                  f"Status da LME: {saida['status']}"]
        for i in range(3):
            partes += [f"{i + 1}º MÊS", sep.join(["Medicamento", "Lote", "Vencimento do Lote", "Quantidade autorizada",
                                                    "Quantidade dispensada", "Data de entrega"])]
            if disp[i]:
                partes.append(sep.join([saida["medicamento"], lote, venc, str(aut[i]), str(disp[i]), datas[i]]))
            else:
                partes.append(sep.join([saida["medicamento"], "", "", str(aut[i]), "", ""]))
    elif estilo == "dispensar":
        partes = [f"Paciente: {nome} · APAC {saida['apac']} · Vigência {br(ini)} a {br(fim)}",
                  f"Status: {saida['status']}", saida["medicamento"], f"Estoque(s): {rnd.randint(0, 300)}",
                  f"Lote(s): {lote}", f"Data Vencimento: {venc}", "Autorizado Dispensar Dispensações Anteriores"]
        for i in range(3):
            ant = f"{datas[i]} - Total Dispensado: {disp[i]}" if disp[i] else "- Total Dispensado: 0"
            partes.append(f"Mês {i + 1}{sep}{aut[i]}{sep}Mês {i + 1}{sep}0{sep}Mês {i + 1}{sep}{ant}")
    else:
        partes = [sep.join(["CID", "APAC", "Estabelecimento", "Medicamento", "Vigência", "Versão", "Status"]),
                  sep.join([rnd.choice(["F840", "F200", "G400", "M058"]), saida["apac"],
                            "FARMÁCIA REGIONAL A (FICTÍCIA)", saida["medicamento"], f"{br(ini)} Até {br(fim)}",
                            f"{rnd.randint(1, 2)}/{rnd.randint(4, 6)}.0", saida["status"]]),
                  "Quantidades autorizadas: " + ", ".join(f"mês {i + 1}={aut[i]}" for i in range(3)),
                  "Já dispensado: " + ", ".join(f"mês {i + 1}={disp[i]}" for i in range(3))]
    texto = "\n".join(partes)
    if rnd.random() < .3:
        texto = texto.replace("\n", rnd.choice([" \n", "\n\n", "\n "]))
    return {"texto": texto, "saida": saida}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--treino", type=int, default=400)
    ap.add_argument("--teste", type=int, default=60)
    a = ap.parse_args()
    PASTA.mkdir(parents=True, exist_ok=True)
    for nome, n, seed in (("treino", a.treino, 1), ("teste", a.teste, 999)):
        rnd = random.Random(seed)
        with open(PASTA / f"{nome}.jsonl", "w", encoding="utf-8") as f:
            for _ in range(n):
                f.write(json.dumps(exemplo(rnd), ensure_ascii=False) + "\n")
        print(f"{nome}: {n} exemplos -> {PASTA / (nome + '.jsonl')}")


if __name__ == "__main__":
    main()
