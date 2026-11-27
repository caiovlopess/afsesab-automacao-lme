"""
Robô de consulta e baixa de LME (Playwright).

Faz o caminho que hoje é manual:
  Listagem (CNS/CPF) -> Detalhar LME -> Dispensar (prediozinho) -> Imprimir RME
e, para a baixa: Manual -> quantidade -> Confirmar -> DISPENSAR.

Uso direto (com navegador visível, bom para gravar o vídeo):
  python -m robo.robo_lme consultar --cns 898000000000001 --visivel
  python -m robo.robo_lme dispensar --cns 898000000000001 --apac <APAC> --med "RISPERIDONA" --qtd 2 --visivel
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from robo import seletores as S  # noqa: E402
from worker import config  # noqa: E402

DATA_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")


def iso(texto: str) -> str | None:
    m = DATA_RE.search(texto or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def so_digitos(t: str) -> str:
    return "".join(c for c in (t or "") if c.isdigit())


class ErroRobo(RuntimeError):
    pass


class RoboAFSESAB:
    def __init__(self, base_url: str | None = None, usuario: str | None = None, senha: str | None = None,
                 headless: bool | None = None, slow_mo: int | None = None, gravar_video: bool | None = None,
                 prints: bool = False):
        self.base_url = (base_url or config.SIM_URL).rstrip("/")
        self.usuario = usuario or config.env("SIM_USUARIO")
        self.senha = senha or config.env("SIM_SENHA")
        self.headless = config.ROBO_HEADLESS if headless is None else headless
        self.slow_mo = config.ROBO_SLOW_MO if slow_mo is None else slow_mo
        self.gravar_video = config.ROBO_GRAVAR_VIDEO if gravar_video is None else gravar_video
        self.prints = prints or os.environ.get("ROBO_PRINTS") == "1"
        self.pasta = config.EVIDENCIAS / "robo"
        self._pw = self._browser = self._ctx = None
        self.page: Page | None = None
        self.passos: list[dict] = []

    # ---------------------------------------------------------------- ciclo de vida
    def __enter__(self):
        self.abrir()
        return self

    def __exit__(self, *exc):
        self.fechar()

    def abrir(self):
        self._pw = sync_playwright().start()
        exe = os.environ.get("PW_CHROME") or None
        self._browser = self._pw.chromium.launch(headless=self.headless, slow_mo=self.slow_mo, executable_path=exe)
        opts = {"viewport": {"width": 1400, "height": 900}, "locale": "pt-BR"}
        if self.gravar_video:
            self.pasta.mkdir(parents=True, exist_ok=True)
            opts["record_video_dir"] = str(self.pasta / "videos")
        self._ctx = self._browser.new_context(**opts)
        self._ctx.set_default_timeout(15000)
        self.page = self._ctx.new_page()
        self._login()

    def fechar(self):
        for obj in (self._ctx, self._browser):
            try:
                obj and obj.close()
            except Exception:
                pass
        if self._pw:
            self._pw.stop()

    def _passo(self, nome: str):
        self.passos.append({"passo": nome, "t": round(time.perf_counter() - self._t0, 3) if hasattr(self, "_t0") else 0})
        if self.prints:
            self.pasta.mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(self.pasta / f"{datetime.now():%Y%m%d_%H%M%S}_{len(self.passos):02d}_{nome}.png"),
                                 full_page=True)

    def _login(self):
        p = self.page
        p.goto(self.base_url + "/login")
        p.fill(S.LOGIN_USUARIO, self.usuario)
        p.fill(S.LOGIN_SENHA, self.senha)
        p.click(S.LOGIN_ENTRAR)
        p.wait_for_load_state()
        if "/login" in p.url:
            raise ErroRobo("Login recusado no sistema (verifique SIM_USUARIO/SIM_SENHA no .env)")

    # ---------------------------------------------------------------- navegação
    def _buscar_e_detalhar(self, cns: str | None, cpf: str | None) -> dict | None:
        p = self.page
        p.goto(self.base_url + S.ROTA_LISTAGEM)
        if cns:
            p.get_by_label(S.CAMPO_CNS, exact=True).fill(so_digitos(cns))
        elif cpf:
            p.get_by_label(S.CAMPO_CPF, exact=True).fill(so_digitos(cpf))
        else:
            raise ErroRobo("Informe CNS ou CPF")
        p.get_by_title(S.BOTAO_PESQUISAR).click()
        p.wait_for_load_state()
        linhas = p.locator(S.TABELA_PACIENTES_LINHAS)
        self._passo("pesquisa")
        if linhas.count() == 0 or S.TEXTO_SEM_RESULTADO in linhas.first.inner_text():
            return None
        cel = [c.strip() for c in linhas.first.locator("td").all_inner_texts()]
        linha = {"nome": cel[0], "cpf": so_digitos(cel[1]), "cns": so_digitos(cel[2]),
                 "data_nasc": iso(cel[3]), "nome_mae": cel[4]}
        linhas.first.get_by_title(S.ACAO_DETALHAR).click()
        p.wait_for_load_state()
        self._passo("detalhar_lme")
        return linha

    def _ler_lmes(self) -> list[dict]:
        p = self.page
        lmes = []
        for tr in p.locator(S.TABELA_LME_LINHAS).all():
            cel = [c.strip() for c in tr.locator("td").all_inner_texts()]
            datas = DATA_RE.findall(cel[4])
            lmes.append({
                "cid": cel[0], "apac": so_digitos(cel[1]), "estabelecimento": cel[2],
                "medicamentos": [m.strip() for m in tr.locator(S.LISTA_MEDS).all_text_contents()],
                "vig_inicio": f"{datas[0][2]}-{datas[0][1]}-{datas[0][0]}" if datas else None,
                "vig_fim": f"{datas[1][2]}-{datas[1][1]}-{datas[1][0]}" if len(datas) > 1 else None,
                "versao": cel[5], "status": " ".join(cel[6].split()),
            })
        return lmes

    def _abrir_dispensa(self, apac: str):
        p = self.page
        linha = p.locator(S.TABELA_LME_LINHAS).filter(has_text=apac)
        if linha.count() == 0:
            raise ErroRobo(f"APAC {apac} não encontrada para este paciente")
        botao = linha.first.get_by_title(S.ACAO_DISPENSAR)
        if botao.count() == 0:
            raise ErroRobo(f"LME {apac} não está disponível para dispensação")
        botao.click()
        p.wait_for_load_state()
        self._passo("tela_dispensar")

    def _ler_dispensa(self) -> dict:
        p = self.page
        mes = int(p.locator(S.CABECALHO_DISPENSA).get_attribute("data-mes-atual"))
        itens = []
        for card in p.locator(S.ITEM_MEDICAMENTO).all():
            def campo(c):
                return card.locator(S.CAMPO_ITEM.format(campo=c)).inner_text().strip()
            autorizado, anteriores = [], []
            for m in (1, 2, 3):
                autorizado.append(int(so_digitos(card.locator(S.AUTORIZADO_MES.format(mes=m)).inner_text()) or 0))
                txt = card.locator(S.ANTERIOR_MES.format(mes=m)).inner_text()
                tot = re.search(r"Total Dispensado:\s*(\d+)", txt)
                anteriores.append({"data": iso(txt), "total": int(tot.group(1)) if tot else 0})
            itens.append({
                "medicamento": card.locator(S.NOME_MEDICAMENTO).inner_text().strip(),
                "estoque": int(so_digitos(campo("estoque")) or 0),
                "lote": campo("lote"), "lote_venc": iso(campo("lote_venc")),
                "autorizado": autorizado, "dispensado": anteriores,
                "saldo_mes_atual": (autorizado[mes - 1] - anteriores[mes - 1]["total"]) if 1 <= mes <= 3 else 0,
            })
        return {"mes_atual": mes, "itens": itens}

    def _ler_rme(self, apac: str) -> str:
        p = self.page
        with self._ctx.expect_page() as nova:
            p.locator(S.TABELA_LME_LINHAS).filter(has_text=apac).first.get_by_title(S.ACAO_IMPRIMIR_RME).click()
        rme = nova.value
        rme.wait_for_load_state()
        texto = rme.inner_text("body")
        if self.prints:
            rme.screenshot(path=str(self.pasta / f"{datetime.now():%Y%m%d_%H%M%S}_rme_{apac}.png"), full_page=True)
        rme.close()
        return texto

    # ---------------------------------------------------------------- operações
    def consultar(self, cns: str | None = None, cpf: str | None = None, ler_rme: bool = False) -> dict:
        """Extrai situação da LME, medicamentos, quantidades e vigência."""
        self._t0 = time.perf_counter()
        self.passos = []
        paciente = self._buscar_e_detalhar(cns, cpf)
        if not paciente:
            return {"encontrado": False, "cns": cns, "cpf": cpf, "tempo_s": round(time.perf_counter() - self._t0, 2)}
        lmes = self._ler_lmes()
        url_paciente = self.page.url
        for lme in lmes:
            if lme["status"] == "Em Dispensação":
                self._abrir_dispensa(lme["apac"])
                lme["dispensa"] = self._ler_dispensa()
                self.page.goto(url_paciente)
            if ler_rme and lme["status"] == "Em Dispensação":
                lme["rme_texto"] = self._ler_rme(lme["apac"])
        return {"encontrado": True, "paciente": paciente, "lmes": lmes,
                "extraido_em": datetime.now().isoformat(timespec="seconds"),
                "tempo_s": round(time.perf_counter() - self._t0, 2), "passos": self.passos}

    def dispensar(self, cns: str, apac: str, medicamento: str, quantidade: int) -> dict:
        """Executa a baixa (dispensação manual). Só deve ser chamado após aprovação do farmacêutico."""
        self._t0 = time.perf_counter()
        self.passos = []
        if quantidade <= 0:
            raise ErroRobo("Quantidade deve ser positiva")
        if not self._buscar_e_detalhar(cns, None):
            raise ErroRobo("Paciente não encontrado")
        self._abrir_dispensa(apac)
        dados = self._ler_dispensa()
        p = self.page
        card = p.locator(S.ITEM_MEDICAMENTO).filter(has=p.locator(S.NOME_MEDICAMENTO, has_text=medicamento))
        if card.count() != 1:
            raise ErroRobo(f"Medicamento '{medicamento}' não encontrado (ou ambíguo) nesta LME")
        item = next(i for i in dados["itens"] if medicamento.upper() in i["medicamento"].upper())
        # dupla checagem na própria tela antes de gravar
        if quantidade > item["saldo_mes_atual"]:
            raise ErroRobo(f"Quantidade {quantidade} maior que o saldo do mês {dados['mes_atual']} "
                           f"({item['saldo_mes_atual']}). Baixa NÃO realizada.")
        if quantidade > item["estoque"]:
            raise ErroRobo("Estoque insuficiente. Baixa NÃO realizada.")
        card.get_by_label(S.RADIO_MANUAL).check()
        p.locator(S.MODAL_MANUAL).wait_for(state="visible")
        p.fill(S.MODAL_QUANTIDADE, str(quantidade))
        self._passo("modal_quantidade")
        p.click(S.MODAL_CONFIRMAR)
        p.locator(S.MODAL_MANUAL).wait_for(state="hidden")
        p.click(S.BOTAO_DISPENSAR)
        p.wait_for_load_state()
        self._passo("resultado_dispensa")
        if p.locator(S.MSG_OK).count():
            msg = p.locator(S.MSG_OK).inner_text().strip()
            protocolo = so_digitos(msg)
            return {"ok": True, "mensagem": msg, "protocolo": protocolo, "mes_ref": dados["mes_atual"],
                    "medicamento": item["medicamento"], "quantidade": quantidade,
                    "tempo_s": round(time.perf_counter() - self._t0, 2)}
        erro = p.locator(S.MSG_ERRO).inner_text().strip() if p.locator(S.MSG_ERRO).count() else "sem resposta"
        return {"ok": False, "mensagem": erro, "tempo_s": round(time.perf_counter() - self._t0, 2)}


def main():
    ap = argparse.ArgumentParser(description="Robô LME (somente contra o simulador local)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("consultar")
    c.add_argument("--cns"); c.add_argument("--cpf"); c.add_argument("--rme", action="store_true")
    d = sub.add_parser("dispensar")
    d.add_argument("--cns", required=True); d.add_argument("--apac", required=True)
    d.add_argument("--med", required=True); d.add_argument("--qtd", type=int, required=True)
    for s in (c, d):
        s.add_argument("--visivel", action="store_true", help="mostra o navegador (bom para gravar vídeo)")
        s.add_argument("--prints", action="store_true", help="salva prints de cada passo em evidencias/robo")
    a = ap.parse_args()
    kw = {"headless": not a.visivel, "slow_mo": 600 if a.visivel else 0, "prints": a.prints}
    with RoboAFSESAB(**kw) as robo:
        if a.cmd == "consultar":
            r = robo.consultar(cns=a.cns, cpf=a.cpf, ler_rme=a.rme)
        else:
            r = robo.dispensar(a.cns, a.apac, a.med, a.qtd)
        if a.visivel:
            time.sleep(2)
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
