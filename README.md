# FitBot

Chatbot académico de planeamento de treino recreativo para adultos saudáveis
(Inteligência Artificial, Mestrado em IA, Universidade do Minho).
Não substitui aconselhamento médico nem profissional.

O planeador combina construção gulosa e pesquisa local. O histórico fica apenas em memória.

Experimenta «Prioridade aos glúteos», «Prefiro máquinas e exercícios de isolamento»,
«Inclui cardio», «Explica o meu plano» e «Cria um plano alternativo». Confirma
a alternativa com «Sim» ou recusa com «Não». No Streamlit, o mapa muscular
surge abaixo das sessões. Usa o rato, o toque ou Tab para ver as séries
diretas semanais de cada músculo na versão selecionada.
A validação automática do catálogo verifica a coerência dos dados. As fichas
pendentes continuam a precisar de revisão técnica e de verificação das fontes.
Cada nova conversa começa sem plano. Podes usar o terminal ou a interface Streamlit.

## Demonstração local

Com o ambiente Python do projeto ativo e o fornecedor configurado, executa

    python -m pip install -r requirements.txt
    python -m pytest -q
    python -m streamlit run app.py

Usa «Nova conversa» entre participantes. A opção «Mostrar interpretação»
permite inspecionar as intenções e os dados extraídos. Ver uma versão antiga
não a restaura. O chat atua sempre sobre a versão atual.

Consulta o [guião de avaliação](docs/guiao.md) e o [relatório provisório](docs/relatorio.md).
Os resultados anteriores à revisão não validam a interface nem as novas regras.

## Alterações de planos na fase 4.1

Depois de criar o plano, podes experimentar estes pedidos.

- «Substitui o supino de segunda por um exercício com halteres.»
- «Troca o treino de segunda com o de quarta.»
- «Reduz o treino de sexta para 40 minutos.»
- «Inclui 20 minutos de cardio no fim de cada sessão.»
- «Não gosto muito daquela remada Pendlay na segunda-feira, podes trocar por outro exercício?»
- «Mostra-me apenas o treino de hoje.»
- «Mostra o histórico.»
- «Desfaz a última alteração.»
- «Volta atrás uma versão.»
- «Compara as versões.»
- «Mostra a versão 1.»
- «Qual é o próximo treino?»
- «Mostra o meu perfil.»
- «Lista exercícios de peito.»
- «Como faço cadeira extensora?»
- «Que alternativas tenho ao supino?»

Se houver várias ocorrências do exercício, escolhe o número ou o dia.
O tempo de cardio contínuo conta para o limite total de cada sessão. Para
reservar 20 minutos de cardio num total de 80, pede «Quero sessões de 80
minutos com 20 minutos de cardio no fim». Se a semana for inviável,
o FitBot mantém o plano anterior.
Para acrescentar um exercício ao plano atual, pede «Adiciona prancha à segunda»
ou «Adiciona 15 minutos de cardio no fim de cada sessão». A proposta preserva
os exercícios, as séries, as pausas e a ordem original. Se faltar tempo, o bot
mostra os novos limites por sessão antes de pedir confirmação. Uma sessão
completa pode receber um lugar extra mediante confirmação. O limite absoluto
é de 180 minutos. Uma adição incompatível deixa a semana intacta.

Usa «Sim» para aplicar, «Não» para recusar e «Desfaz» para recuperar a versão
anterior. A reconstrução da semana e a eliminação do plano requerem confirmação.
Apagar o plano elimina as versões anteriores. Fechar a conversa perde o estado.

O catálogo tem 177 exercícios. As variantes novas estão marcadas como pendentes
de revisão. Os nomes alternativos incluem cadeira extensora, flexora, prensa e RDL.
Uma troca incompatível preserva o exercício original. Se houver opções, responde
com o número ou pede «troca por outro». Uma consulta de versões não altera o plano.
«Cancelar» abandona uma proposta. «Desfazer» recupera a versão anterior.
Depois de pedir a eliminação, confirma imediatamente com «sim» ou «confirmo».
Uma nova pergunta abandona a eliminação pendente.

Os [testes da fase 4](tests/test_modifications.py) usam dados locais e um
fornecedor simulado. As medições da fase 3.2 são anteriores a estas alterações.

Para avaliar isoladamente as operações da fase 4.1 com o fornecedor configurado,
usa o conjunto de 26 mensagens. Não contém conversas completas.

    python -m src.llm.evaluate --split operations --dialogues none --trace operacoes.json

## Conversar no terminal
    python -m src.dialogue.cli

Com `LLM_PROVIDER=mock` usa um interpretador por regras, limitado a frases simples em pt-PT.
Com Ollama: `ollama pull qwen3.5:4b` e, no `.env`, `LLM_PROVIDER=ollama` e `LLM_MODEL=qwen3.5:4b`.
O Qwen 3.5 4B foi testado localmente. Verifica a ligação com `python -m src.llm.check`. Sem .env, o modo predefinido é mock.

Exemplo de plano: `python -m src.planner.plan_generator` · Algoritmo: [docs/algorithm.md](docs/algorithm.md).

## Instalação
    conda env create -f environment.yml
    conda activate chatbot

Se o ambiente já existir: `pip install -r requirements.txt`.

## Verificação
    pytest
    python -m src.services.exercise_service   # valida o dataset e mostra a cobertura

Configuração: copiar `.env.example` para `.env`.
Decisões técnicas e pendências: [docs/decisions.md](docs/decisions.md).

## Requisitos externos
| O quê | Para quê | Como obter |
|---|---|---|
| Conda (Miniconda ou Anaconda) | ambiente Python | instalador oficial |
| Ollama, em execução | LLM local (opcional) | ollama.com |
| Modelo `qwen3.5:4b` (4 GB) | interpretar mensagens | `ollama pull qwen3.5:4b` |

Os pacotes Python são instalados pelo `environment.yml`.
Para confirmar a ligação ao LLM: `python -m src.llm.check`.

## Fase 3.2

A gestão de diálogo valida alterações por grupos de campos e preserva o plano até
à confirmação. Um pedido ambíguo como “45 ou 60 minutos” permite responder
“a segunda opção”. As consultas “Mostra segunda” e “E quarta?” mantêm o perfil.
O Ollama recebe o esquema JSON completo. Os fornecedores compatíveis com OpenAI
continuam em modo JSON com validação local.

Para atualizar uma cópia existente, conserva o teu ficheiro local `.env`.
Num projeto novo, copia `.env.example` para `.env` para ativar o Ollama.

    python -m pytest -q
    python -m src.llm.check
    python -m src.llm.evaluate

Consulta o [protocolo de avaliação](docs/evaluation.md) para interpretar os resultados.

Com uma proposta pendente, «sim» e «não» isolados funcionam como os botões
de confirmação e são processados localmente. Uma resposta com mais instruções
passa pelo modelo. Repetir a confirmação depois de concluída não cria outra versão.

Após os controlos de segurança, o Qwen recebe a mensagem de texto livre, até três trocas
recentes, o perfil, os exercícios da semana e as operações pendentes.
O Python valida a resposta e executa as ações permitidas. Uma intenção errada
ou desconhecida permanece visível em `--debug`. As regras de interpretação
só entram quando o fornecedor falha ou não devolve uma resposta estruturada
utilizável após nova tentativa. Apagar o plano exige um pedido explícito e confirmação.
O histórico recente pode conter informação pessoal. Se usares um fornecedor
externo, esse contexto também é enviado ao fornecedor.

Para comparar regras, modelo e sistema com recurso a regras em caso de falha nas 30 mensagens reservadas
e executar as 20 conversas com o fornecedor do .env, usa

    python -m src.llm.evaluate --split test --trace respostas.json > resultados.json

Para avaliar só as regras, acrescenta `--rules`. Para omitir as conversas,
acrescenta `--dialogues none`. Sem argumentos, o comando usa as 114 mensagens
de desenvolvimento e as 20 conversas.
