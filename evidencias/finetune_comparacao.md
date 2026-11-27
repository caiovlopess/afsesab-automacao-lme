# Fine-tuning: base x base+RAG x ajustado x ajustado+RAG

Modelo base: `Qwen/Qwen2.5-0.5B-Instruct` | LoRA r=16 | treino: 200 exemplos, 1 época(s), 1062 s em cpu | perda 0.0563 -> 0.0006
Teste: 30 exemplos que o modelo não viu | custo de API: R$ 0,00 em todas (modelo local)

| Configuração | JSON válido | Registro 100% certo | Acerto por campo | Latência média | Tokens entrada / saída | Horas de máquina por 1.000 |
|---|---:|---:|---:|---:|---:|---:|
| base | 100.0% | 0.0% | 54.8% | 14.07 s | 342 / 118 | 3.91 h |
| base + RAG | 100.0% | 46.7% | 85.7% | 17.52 s | 934 / 126 | 4.87 h |
| ajustado (LoRA) | 100.0% | 96.7% | 99.0% | 14.66 s | 342 / 115 | 4.07 h |
| ajustado + RAG | 100.0% | 66.7% | 92.9% | 17.3 s | 934 / 115 | 4.81 h |

Acerto por campo:

| Campo | base | base + RAG | ajustado (LoRA) | ajustado + RAG |
|---|---:|---:|---:|---:|
| apac | 63.3% | 100.0% | 100.0% | 100.0% |
| vig_inicio | 96.7% | 73.3% | 100.0% | 73.3% |
| vig_fim | 96.7% | 96.7% | 100.0% | 80.0% |
| status | 93.3% | 100.0% | 100.0% | 100.0% |
| medicamento | 23.3% | 100.0% | 100.0% | 100.0% |
| autorizado_mes | 3.3% | 73.3% | 96.7% | 100.0% |
| dispensado_mes | 6.7% | 56.7% | 96.7% | 96.7% |