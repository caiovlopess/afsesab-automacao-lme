"""
Seletores das telas. Ficam isolados aqui: para apontar o robô para outra
versão das telas basta ajustar este arquivo, sem mexer na lógica.
(No projeto, o robô roda SOMENTE contra o simulador local com dados fictícios.)
"""
LOGIN_USUARIO = "#usuario"
LOGIN_SENHA = "#senha"
LOGIN_ENTRAR = "#entrar"

ROTA_LISTAGEM = "/lme"
CAMPO_CNS = "CNS"            # aria-label / rótulo do campo
CAMPO_CPF = "CPF"
BOTAO_PESQUISAR = "Pesquisar"  # title do botão laranja (lupa)
TABELA_PACIENTES_LINHAS = "#tabela-pacientes tbody tr"
TEXTO_SEM_RESULTADO = "Nenhum registro encontrado"
ACAO_DETALHAR = "Detalhar LME"  # title do ícone verde

PACIENTE_CAMPO = '#dados-paciente [data-campo="{campo}"]'
TABELA_LME_LINHAS = "#tabela-lme tbody tr"
LISTA_MEDS = ".lista-meds li"
ACAO_DISPENSAR = "Dispensar"     # title do "prediozinho"
ACAO_IMPRIMIR_RME = "Imprimir RME"

CABECALHO_DISPENSA = "#cabecalho-lme"
ITEM_MEDICAMENTO = ".item-medicamento"
NOME_MEDICAMENTO = ".nome-medicamento"
CAMPO_ITEM = '[data-campo="{campo}"]'
AUTORIZADO_MES = '[data-autorizado-mes="{mes}"]'
ANTERIOR_MES = '[data-anterior-mes="{mes}"]'
RADIO_MANUAL = "Manual"
MODAL_MANUAL = "#modal-manual"
MODAL_QUANTIDADE = "#qtd-manual"
MODAL_CONFIRMAR = "#btn-confirmar-manual"
BOTAO_DISPENSAR = "#btn-dispensar"
MSG_OK = "#msg-ok"
MSG_ERRO = "#msg-erro"
