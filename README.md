# FitBot

Chatbot académico de planeamento de treino recreativo para adultos saudáveis
(Inteligência Artificial, Mestrado em IA, Universidade do Minho).
Não substitui aconselhamento médico nem profissional.

**Estado:** Fase 3.2 (dataset, planeador, diálogo e integração com LLM).
Ainda não existe persistência, alteração local de planos nem interface.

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

O interpretador combina o Qwen com regras para ler horários, corrigir dias e
distinguir o equipamento disponível do que falta. Em modo `--debug`, a CLI
indica quando as regras alteraram a interpretação do modelo.

Para comparar regras, modelo e sistema híbrido nas 30 mensagens reservadas
e executar as 20 conversas com o fornecedor do .env, usa

    python -m src.llm.evaluate --split test --trace respostas.json > resultados.json

Para avaliar só as regras, acrescenta `--rules`. Para omitir as conversas,
acrescenta `--dialogues none`. Sem argumentos, o comando usa as 114 mensagens
de desenvolvimento e as 20 conversas.
