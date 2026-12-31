# Guião de avaliação do FitBot

**Objetivo** — observar se cinco pessoas conseguem usar o protótipo sem conhecer os comandos. Reservar cerca de 15 minutos por participante. Usar o mesmo modelo, versão de código e ambiente em todas as sessões.

## Preparação

1. Confirmar que os testes passam e registar o resultado e a versão do código.
2. Executar a avaliação de operações indicada no README e guardar a saída separada dos resultados históricos.
3. Abrir o Streamlit, deixar a interpretação oculta e iniciar uma conversa nova por pessoa. Usar o fornecedor local e perfis fictícios. Não recolher nomes nem informação de saúde.
4. Explicar que se está a avaliar a aplicação, pedir consentimento e permitir desistir. Não pedir que executem fisicamente qualquer exercício.

## Tarefas

Ler apenas a coluna do pedido. Deixar a pessoa escolher as palavras e registar a primeira tentativa antes de ajudar.

| ID | Pedido | Critério de sucesso |
|---|---|---|
| T1 | Procura exercícios de peito. A seguir, pergunta pelos de pernas sem repetir o pedido completo. | Recebe duas listas dos grupos certos. |
| T2 | Cria um plano de hipertrofia para alguém intermédio com ginásio completo, segunda, quarta e sexta, uma hora por dia. | Há três sessões nos dias certos e nenhuma excede uma hora. |
| T3 | Pede a técnica de um exercício do plano e depois consulta o perfil. | A resposta identifica o exercício e preserva equipamento e versão. |
| T4 | Escolhe um exercício que queiras trocar, pede uma alternativa e aplica-a. Desfaz a mudança. | Só muda a posição escolhida e o plano inicial é recuperado. |
| T5 | Indica que passaste a poder treinar apenas terça e quinta. Recusa a proposta de substituir a semana. | Pede confirmação e mantém os dias, perfil e versão originais. |
| T6 | Pergunta o significado de um conceito de treino e pede uma explicação adicional sem repetir o conceito. | A continuação mantém o assunto. Registar uma breve justificação. |

Se T2 falhar, ajudar a preparar o plano necessário para T3 a T5 e registar essa intervenção. Distinguir uma tarefa bloqueada de uma falha observada. No final, perguntar «Em que momento o FitBot fez algo inesperado?» e pedir uma classificação de facilidade de 1 a 5.

## Registo e análise

Usar uma linha por tarefa no ficheiro participantes.csv. Contar cada mensagem ou ação enviada ao bot como um turno. Cronometrar desde o fim da leitura até ao sucesso ou desistência. Classificar como sem_ajuda, com_ajuda, falhou ou bloqueada. Deixar em branco o que não foi medido.

Apresentar por tarefa as contagens em cada categoria e a mediana de tempo e turnos das conclusões sem ajuda. Assinalar alterações indevidas individualmente. Não inferir resultados para a população a partir de cinco pessoas. Depois de corrigir falhas, repetir as frases como regressão e reservar novas formulações para testar generalização.
