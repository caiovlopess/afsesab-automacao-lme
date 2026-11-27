# Regras operacionais da LME no CEAF (resumo simplificado para o projeto)

Resumo didático usado pelo assistente. Base: normas do Componente Especializado da
Assistência Farmacêutica (CEAF) do Ministério da Saúde. Não substitui a norma oficial.

## O que é a LME
A LME (Laudo de Solicitação, Avaliação e Autorização de Medicamentos do Componente
Especializado) é o documento que solicita e, depois de avaliado, autoriza a dispensação
de medicamentos do CEAF para um paciente. Cada LME autorizada gera uma APAC, que é o
número usado para acompanhar a dispensação.

## Vigência de 3 meses (competências)
Uma LME autorizada vale por 3 competências (3 meses seguidos). Na tela, a vigência aparece
como "01/10/2026 Até 31/12/2026", por exemplo. O mês 1 é o mês de início da vigência,
o mês 2 é o seguinte e o mês 3 é o último. Fora desse período a LME não permite dispensação.

## Quantidade autorizada por mês
Para cada medicamento, a LME define a quantidade autorizada em cada um dos 3 meses.
Em cada mês só pode ser dispensado até o autorizado daquele mês. O saldo do mês é
o autorizado menos o que já foi dispensado no mesmo mês. Quantidade não retirada em
um mês não passa automaticamente para o mês seguinte.

## Status da LME
- Em Dispensação: LME autorizada e vigente; permite dispensar o saldo do mês atual.
- Aguardando Avaliação: LME enviada e ainda não avaliada; NÃO permite dispensar.
- Devolvida: LME devolvida para correção (documento ou informação faltando); NÃO permite dispensar.
- Indeferida: pedido negado na avaliação; NÃO permite dispensar.
- LME Encerrado: vigência terminou ou foi substituída; NÃO permite dispensar.

## Renovação da LME
Como a LME vale por 3 meses, o tratamento contínuo exige renovação. A boa prática é
iniciar a renovação no 3º mês de vigência (ou quando faltarem 30 dias ou menos para o fim),
para não interromper o tratamento. Se a LME já estiver encerrada, é preciso uma nova LME
avaliada antes de qualquer nova dispensação.

## Quando a dispensação pode ser feita
A dispensação só pode ser registrada quando, ao mesmo tempo: o status é "Em Dispensação",
a data atual está dentro da vigência, existe saldo no mês atual e há estoque do medicamento
com lote dentro da validade.

## Registro da dispensação (baixa)
Ao dispensar, o sistema registra data, medicamento, lote, quantidade e paciente. A baixa
manual exige informar a quantidade, confirmar e depois acionar DISPENSAR. Quantidade acima
do saldo do mês deve ser recusada.
