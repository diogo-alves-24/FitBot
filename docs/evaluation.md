# Avaliação do FitBot

O avaliador atual regista em `model_only` as respostas estruturadas do modelo,
mesmo quando a intenção está errada. `rules_only` é uma comparação independente.
As métricas principais incluem regras apenas se a extração falhar. A taxa dessas
falhas é `fallback_rate`. O ficheiro de detalhe indica a origem e o resultado
em `source` e `pipeline`. A coleção de operações ganhou três casos de regressão.
Para verificar memória, usa também as conversas completas.

## Resultados históricos da fase 3.2 com correções por regras

As medições usam o Qwen 3.5 4B através do Ollama local, temperatura zero e
raciocínio desativado. As mensagens foram escritas para este projeto em pt-PT.
São exemplos sintéticos. Não houve um estudo com utilizadores.

## Comparação com a fase 3.1

| Sistema nas 114 mensagens originais | Intenções | Precisão | Recall | F1 |
|---|---:|---:|---:|---:|
| Qwen 3.1 | 72,81% | 91,89% | 62,96% | 74,73% |
| Qwen 3.2 | 98,25% | 89,32% | 85,19% | 87,20% |
| Regras 3.2 | 100% | 100% | 100% | 100% |
| Híbrido 3.2 | 100% | 100% | 100% | 100% |

3.1 e 3.2 designam versões do FitBot. A taxonomia de saída foi simplificada,
o prompt mudou e os exemplos já eram conhecidos. A precisão do modelo isolado
baixou, mas o recall subiu. As regras foram afinadas com estes casos.
As respostas reais do modelo foram guardadas durante o desenvolvimento e
reutilizadas para pontuar as regras finais sem repetir a inferência.
A latência de desenvolvimento representa as chamadas capturadas.
[Execução original](results/qwen_31.json) · [Desenvolvimento](results/qwen_32_dev.json)

## Validação e teste final

O primeiro ensaio de validação com 40 mensagens diferentes deu 93,02% de F1
híbrido. Após correções, a repetição com as mesmas respostas deu 97,67%.
[Validação inicial](results/qwen_32_validation_initial.json) ·
[Repetição das respostas](results/qwen_32_validation_replay.json)

Reservaram-se outras 30 mensagens sem sobreposição textual e sem ajustes posteriores.
Cada sistema recebeu as mesmas entradas. O híbrido reutilizou a saída do Qwen.

| Sistema no teste final | Intenções | Precisão | Recall | F1 |
|---|---:|---:|---:|---:|
| Regras | 83,33% | 93,75% | 88,24% | 90,91% |
| Qwen | 96,67% | 80,00% | 82,35% | 81,16% |
| Híbrido | 100% | 86,49% | 94,12% | 90,14% |

O híbrido acertou mais intenções e recuperou mais informação. As regras tiveram
o F1 mais alto por 0,77 pontos percentuais. A amostra é pequena e não sustenta
uma conclusão sobre superioridade geral. A latência média foi de 965 ms por
mensagem isolada. Houve cinco intervenções das regras e zero falhas de extração.
O [relatório de teste](results/qwen_32_test.json) regista quatro mensagens com
erros de campos no híbrido. Houve confusão entre quarta e quinta, classificação
de casa sem equipamento apesar da kettlebell, adição indevida de halteres e
preferências de treino inventadas. A validação de tipos não deteta todos estes
erros semânticos. A avaliação isolada ocorre antes da validação do perfil completo.

## Conversas

As [seis conversas originais](results/dialogues_original.json) passaram de 4/6
para 6/6. As [14 adicionais](results/dialogues_extra.json) passaram de 11/14
na primeira iteração para 14/14 após corrigir frequência e negação. No conjunto
foram 50 turnos sem fallback. Os identificadores de cada relatório são locais.
Estas conversas são testes de regressão. Incluem respostas tratadas diretamente
em Python, como confirmação e segurança. Nem todos os turnos invocam o modelo.

## Reproduzir

Com o ambiente chatbot ativo, o Ollama iniciado e o .env configurado, executar
na raiz do projeto

    python -m pytest -q
    python -m src.llm.check
    python -m src.llm.evaluate --split dev --dialogues original
    python -m src.llm.evaluate --split validation --dialogues none
    python -m src.llm.evaluate --split test --dialogues none --trace respostas.json > resultados.json
    python -m src.llm.evaluate --rules

Por omissão são executadas as 114 mensagens e as 20 conversas. A opção
`--limit 5` limita apenas as mensagens isoladas. O fornecedor OpenAI, se
selecionado, envia os exemplos para a API configurada e pode implicar custos.
O ficheiro de trace é opcional e contém as respostas originais, incluindo
tentativas de correção. Os relatórios incluídos guardam métricas e divergências.

## Métricas

- Os valores na raiz medem o híbrido. model_only mede extrações do modelo aceites
  pelo parser, rules_only mede regras isoladas. Sem modelo, a raiz reflete as regras.
- intent_accuracy exige igualdade entre o conjunto previsto e o esperado.
- As métricas slot_precision, slot_recall e slot_f1 agregam pares campo/valor.
  Cada elemento de lista conta uma vez. Retirar e acrescentar são operações distintas.
- json_validity mede objetos JSON nas respostas recebidas, incluindo repetições.
  valid_model_output mede mensagens com extração aceite sem campos inválidos.
  fallback_rate mede falhas de extração que ativaram as regras. assisted_cases
  conta respostas aceites que as regras modificaram. null significa ausência de medida.
- mean_ms mede o tempo médio das mensagens isoladas. A carga do Mac, a versão do
  Ollama e o estado do modelo afetam este valor.
- joint_goal_accuracy compara objetivo, nível, frequência, duração e local em cada
  turno. task_success exige o estado e a existência de plano esperados em todos os
  turnos e verificações específicas de ações. Não certifica toda a resposta textual.
