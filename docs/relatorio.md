# FitBot · Planeamento de treino através de diálogo em português

**Relatório provisório para a demonstração**  
Mestrado em Inteligência Artificial · Universidade do Minho

## Objetivo e pergunta de investigação

O FitBot transforma uma conversa em português europeu num plano semanal de treino recreativo para adultos. A pergunta central é se a combinação de um modelo de linguagem e regras explícitas melhora a interpretação dos pedidos e permite alterar um plano sem perder as restrições já indicadas.

Um pedido curto pode depender do turno anterior. Depois de «Mostra exercícios de peito», «E os de pernas?» deve conservar a operação de consulta e mudar o grupo muscular. Já «Não gosto do supino, podes trocar?» contém uma negação, mas pede uma alteração. Estes casos motivam a avaliação em diálogos completos.

## Arquitetura

O gestor de diálogo verifica primeiro os sinais de segurança. Em seguida, o modelo propõe intenções e campos estruturados. Regras locais tratam referências, ambiguidades, pedidos explícitos e confirmações. Se o fornecedor estiver indisponível há uma interpretação por regras com cobertura limitada.

O perfil reúne objetivo, experiência, disponibilidade, duração, local, equipamento e preferências. O planeador filtra os exercícios incompatíveis, compara divisões semanais e preenche sessões por ordem de prioridade. Uma heurística gulosa escolhe os exercícios. Um validador independente verifica os limites de tempo, o volume, a recuperação e os movimentos obrigatórios. A procura é limitada e pode falhar mesmo quando existe uma solução.

As edições usam uma cópia e só são aceites após validação. Uma mudança global de disponibilidade requer confirmação. Uma troca local válida pode ser desfeita através do histórico da sessão. Tanto a interface de terminal como a de Streamlit usam o mesmo gestor. O estado da conversa fica em memória, sem SQLite.

## Revisão do protótipo

A revisão introduziu tratamento explícito de exclusões múltiplas, recusas e pedidos de troca. A deteção de sintomas reconhece algumas negações coordenadas e distingue exemplos de idade e de tempo de experiência. São regras linguísticas limitadas, sem capacidade de avaliação clínica.

Em perguntas gerais, o modelo recebe o perfil sem os campos de nome e identificadores, além do par anterior de pergunta e resposta, limitado em comprimento. A explicação do plano usa os dados da semana e omite as pontuações internas. A memória de perguntas gerais cobre uma continuação curta e pode perder referências mais antigas.

Para sessões longas, o gerador pode acrescentar séries dentro dos limites. A duração pedida é um teto. O validador verifica se há exercícios distintos para as posições obrigatórias e avisa quando o catálogo não oferece uma opção compatível. A estimativa de volume ponderado soma meia série por músculo secundário. Os limites diretos continuam independentes. Os parâmetros de tempo e o peso de 0,5 são heurísticas do projeto que precisam de avaliação.

## Resultados históricos

O ficheiro `docs/results/qwen_32_test.json` regista 30 exemplos de teste da fase 3.2 com Qwen3.5 4B. A exatidão mede a proporção de intenções corretas. A precisão dos campos mede a fração de valores extraídos que estão corretos e a cobertura mede a fração de valores esperados recuperados. O F1 combina precisão e cobertura pela média harmónica.

| Método | Exatidão da intenção | Precisão dos campos | Cobertura | F1 |
|---|---:|---:|---:|---:|
| Regras | 83,33% | 93,75% | 88,24% | 90,91% |
| Modelo | 96,67% | 80,00% | 82,35% | 81,16% |
| Híbrido | 100,00% | 86,49% | 94,12% | 90,14% |

O híbrido acertou a intenção nos 30 exemplos, mais um do que o modelo isolado. Recuperou mais campos esperados, mas produziu mais falsos positivos do que as regras. O F1 das regras superou o híbrido em 0,77 pontos percentuais. A latência média registada foi de 965 ms. Esta amostra sintética é pequena e antecede as alterações às operações, ao planeador e à interface.

## Avaliação ainda necessária

A última execução comunicada pelo autor teve 182 testes aprovados antes desta revisão. A nova bateria de regressão, a avaliação de operações com o fornecedor real e o estudo de usabilidade ainda não têm resultados. O guião prevê cinco participantes e seis tarefas por participante. Serão registados sucesso sem ajuda, pedidos de ajuda, turnos, tempo e alterações indevidas. Os casos usados para ajustar as regras devem ser identificados como regressão e separados de novas formulações espontâneas.

## Catálogo e limitações

Dos 177 registos, 103 têm uma referência associada ao movimento e 74 continuam sem referência. Os 177 aguardam revisão. A correspondência de um nome com um movimento publicado não comprova a origem das instruções, dos tempos, das variantes ou dos valores de prescrição. A revisão deve verificar esses campos individualmente e registar o responsável e a data antes de mudar o estado.

As referências de movimentos incluem [Free Exercise DB](https://github.com/yuhonas/free-exercise-db/blob/main/dist/exercises.json), [NHS](https://www.nhs.uk/live-well/exercise/strength-exercises/), [ACE](https://www.acefitness.org/resources/everyone/exercise-library/14/bird-dog/) e [Mayo Clinic](https://www.mayoclinic.org/healthy-lifestyle/fitness/in-depth/core-strength/art-20546851).

## Conclusão provisória

Os resultados históricos justificam testar a abordagem híbrida em conversas com vários turnos. A decisão de entrega depende sobretudo de o utilizador conseguir corrigir uma interpretação, conservar as exclusões e recuperar o plano anterior sem alterações inesperadas. A eficácia do treino e a segurança clínica ficam fora do alcance desta avaliação.
