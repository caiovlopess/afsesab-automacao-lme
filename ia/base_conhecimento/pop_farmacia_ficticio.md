# POP - Procedimento Operacional Padrão da Farmácia Regional A (FICTÍCIO, criado para o projeto)

## Atendimento ao paciente
1. Pedir o CNS ou o CPF do paciente (ou do responsável).
2. Consultar a situação da LME (o robô faz a consulta e traz medicamento, quantidade e vigência).
3. Conferir se a LME está "Em Dispensação", vigente e com saldo no mês atual.
4. Se puder dispensar, registrar uma PROPOSTA de baixa. A baixa só é executada depois
   que um farmacêutico aprovar.

## Quem pode fazer o quê
- Atendente: consulta a situação da LME, vê CPF e CNS somente mascarados e pode propor a baixa.
- Farmacêutico: vê os dados completos do paciente e é o único que aprova ou rejeita a baixa.
  Quem propôs uma baixa não pode aprová-la (segregação de funções).
- Auditor: consulta somente a trilha de auditoria.
- Robô: executa no sistema apenas baixas já aprovadas.

## Proteção de dados do paciente (LGPD)
CPF, CNS e nome da mãe são dados pessoais; informação de saúde é dado pessoal sensível.
O atendente não deve anotar nem repassar documentos completos. Nenhum dado de paciente
pode ser enviado para serviços externos: o assistente de IA roda localmente.

## Quando a LME está para vencer
No 3º mês de vigência, avisar o paciente para trazer a documentação de renovação
(laudo/receita atualizados e exames exigidos pelo protocolo da doença).

## Estoque e validade
Antes de dispensar, conferir se há estoque suficiente e se o lote está dentro da validade.
Sem estoque, não registrar a baixa: orientar o paciente e registrar a pendência.
