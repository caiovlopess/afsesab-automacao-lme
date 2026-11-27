# Guia de extração de dados da LME (formato de saída usado pelo sistema)

## Campo apac
Número da APAC da LME: 13 dígitos, começa com 29. Aparece como "Número da APAC", "APAC" ou
na coluna APAC da linha da LME. Não confundir com o CID (letra + 3 dígitos, ex.: F840) nem
com o lote do medicamento (8 dígitos) nem com o CNS (15 dígitos).

## Campos vig_inicio e vig_fim
Vigência da LME. Na tela aparece como "01/10/2026 a 31/12/2026" ou "01/10/2026 Até 31/12/2026".
No JSON, as duas datas vão no formato AAAA-MM-DD: vig_inicio = 2026-10-01, vig_fim = 2026-12-31.

## Campo status
Um destes textos, exatamente: Em Dispensação, LME Encerrado, Aguardando Avaliação, Devolvida, Indeferida.

## Campo medicamento
A descrição completa do medicamento como aparece na tela, em texto (não em lista),
incluindo a apresentação entre parênteses. Ex.: "RISPERIDONA 1,0 MG/ML SOLUÇÃO ORAL (POR FRASCO DE 30 ML)".

## Campos autorizado_mes e dispensado_mes
Listas com exatamente 3 números inteiros, um por mês da LME (mês 1, mês 2, mês 3).
autorizado_mes vem de "Quantidade autorizada" ou da coluna Autorizado. dispensado_mes vem de
"Quantidade dispensada" ou de "Total Dispensado"; mês sem entrega = 0.
Ex.: {"autorizado_mes": [2, 2, 2], "dispensado_mes": [2, 1, 0]}
