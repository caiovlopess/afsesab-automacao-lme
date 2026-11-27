# Consultas lentas: antes e depois da otimização

| Consulta | Antes (ms, mediana de 7) | Depois (ms, mediana de 7) | Ganho |
|---|---:|---:|---:|
| Busca de paciente por CNS (toda consulta do atendente começa aqui) | 22.81 | 0.02 | 1267x |
| Histórico de dispensações de um paciente (mostrado em cada consulta) | 54.05 | 0.03 | 1743x |
| Busca de paciente por parte do nome (campo 'Nome do Paciente' da tela) | 68.56 | 5.26 | 13x |

Planos completos em evidencias/planos/
