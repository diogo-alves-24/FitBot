"""Demonstração local do FitBot. Estado limitado à sessão do navegador."""
from inspect import signature

import streamlit as st
from streamlit.components.v1 import html as embed_html

from src.muscle_map import muscle_map
from src.chat_layout import render_message

from src.dialogue.dialogue_manager import DialogueManager
from src.dialogue.plan_edits import _profile
from src.dialogue.response_generator import MUSCLES, T, warmup, warnings_text
from src.llm.factory import create_provider
from src.models.conversation import ConversationState
from src.planner.plan_validator import validate_plan
from src.utils.config import load_settings

st.set_page_config(page_title="FitBot · Treino semanal", page_icon="🏋️", layout="wide")

st.html("""
<style>
    [data-testid="stMainBlockContainer"] {
        padding-top: 3.5rem;
    }
    [data-testid="stSidebarUserContent"] {
        padding-top: 1rem;
    }
    /* Reservar espaço para o título e a caixa de escrita em ecrãs baixos. */
    .st-key-chat_history,
    [data-testid="stVerticalBlockBorderWrapper"]:has(> .st-key-chat_history),
    [data-testid="stLayoutWrapper"]:has(> .st-key-chat_history) {
        max-height: max(320px, calc(100dvh - 13rem));
        overflow-y: auto;
    }
    @media (max-width: 760px) {
        .st-key-chat_history {
            max-height: 55dvh;
        }
    }
</style>
""")

EQUIPMENT = dict(dumbbells="Halteres", barbell="Barra", bench="Banco", rack="Suporte",
                 pull_up_bar="Barra de elevações", dip_bars="Paralelas", resistance_bands="Elásticos",
                 kettlebell="Kettlebell", cable_machine="Polia", chest_press_machine="Máquina de peito",
                 shoulder_press_machine="Máquina de ombros", pec_deck_machine="Peck deck",
                 lat_pulldown_machine="Puxador", row_machine="Máquina de remada",
                 leg_press_machine="Prensa", leg_extension_machine="Extensora",
                 leg_curl_machine="Flexora", hip_abduction_machine="Abdutora",
                 hip_adduction_machine="Adutora", calf_raise_machine="Máquina de gémeos",
                 treadmill="Passadeira", stationary_bike="Bicicleta", stair_climber="Escadas",
                 elliptical="Elíptica", nordic_anchor="Suporte para flexão nórdica")


def queue(message):
    st.session_state["queued"] = message


def restart():
    for key in ("conversation", "manager", "queued", "version", "draft", "reset_session"):
        st.session_state.pop(key, None)


def render_exercise(item, day, profile, editable):
    ex = bot.generator.by_id[item.exercise_id]
    options = [opt for opt in ex.equipment_options if set(opt) <= profile.effective_equipment()]
    equipment = " + ".join(EQUIPMENT[x] for x in min(options, key=len)) if options else ""
    amount = f"{item.duration_seconds} s" if item.duration_seconds else f"{item.reps_min}–{item.reps_max} rep."
    if ex.exercise_type == "cardio" and item.duration_seconds and item.duration_seconds % 60 == 0:
        amount = f"{item.duration_seconds // 60} min"
    with st.expander(f"{ex.name.pt_PT}  ·  {item.sets} × {amount}"):
        st.caption(f"{MUSCLES[ex.primary_muscle]}  /  {equipment or 'Peso corporal'}  /  "
                   f"Descanso de {item.rest_seconds} s")
        st.write(ex.instructions_pt)
        if ex.review_status != "reviewed":
            st.caption("Revisão técnica pendente" + ("" if ex.source else " · Sem fonte registada"))
        if ex.source and ex.source.startswith("https://"):
            st.markdown(f"[Fonte do catálogo]({ex.source})")
        if item.score:
            st.caption(f"Pontuação de seleção · {item.score.total:.2f} em 1")
        st.caption("A evitar — " + " ".join(ex.common_mistakes_pt))
        if editable:
            st.button("Ver alternativas", key=f"alt_{day}_{ex.id}", on_click=queue,
                      args=(f"Que alternativas tenho ao {ex.name.pt_PT} de {T['days'][day]}?",))


def render_week(plan, profile, editable, show_interpretation):
    report = validate_plan(plan, profile, bot.generator.by_id, bot.generator.rules)
    if not report.is_valid:
        st.error("Esta versão não passou a validação. Revê o plano antes de continuar.")
        return
    st.caption(f"{T['splits'][plan.split].capitalize()}  /  {len(plan.sessions)} sessões  /  "
               f"Versão {plan.version}")
    week = plan.week()
    tabs = st.tabs([T["days"][day][:3] for day, _ in week])
    for tab, (day, session) in zip(tabs, week):
        with tab:
            if session is None:
                st.info(f"{T['days'][day]} · Dia de descanso")
                continue
            minutes = (session.estimated_duration_seconds + 59) // 60
            st.markdown(f"**{T['days'][day]}** · {minutes} min · {len(session.exercises)} exercícios")
            if session.approved_extension_minutes:
                st.caption(f"Limite confirmado para esta sessão · {session.approved_extension_minutes} min")
            st.info(warmup(session, bot.generator.by_id))
            for item in session.exercises:
                render_exercise(item, day, profile, editable)
    st.divider()
    st.markdown("#### Mapa muscular da semana")
    st.caption("Passa o rato, toca ou usa Tab para consultar as séries diretas. "
               "Cada série conta apenas para o músculo principal do exercício.")
    embed_html(muscle_map(report.direct_sets), height=475)
    if not show_interpretation:
        return

    with st.expander("Como foi construída a semana"):
        st.text("\n".join(plan.split_reasons))
        st.caption("A cobertura mede a frequência direta dos grupos principais. "
                   "A pesquisa local só aceita melhorias válidas da semana completa.")
    if report.warnings:
        with st.expander("Notas sobre a semana"):
            st.text(warnings_text(report.warnings))
    with st.expander("Volume semanal estimado"):
        st.caption("A coluna ponderada soma 0,5 por série indireta. É uma heurística do projeto.")
        st.table([{"Músculo": MUSCLES[m], "Séries diretas": report.direct_sets[m],
                   "Ponderadas": n} for m, n in report.weighted_sets.most_common()])


settings = load_settings()
if "manager" not in st.session_state:
    try:
        st.session_state.manager = DialogueManager(create_provider(settings))
    except ValueError:
        st.error("Revê o fornecedor e o modelo configurados no ficheiro .env.")
        st.stop()
    st.session_state.conversation = ConversationState()

bot = st.session_state.manager
state = st.session_state.conversation
message = st.session_state.pop("queued", None)
if message:
    with st.spinner("A preparar a resposta…"):
        bot.handle(state, message)
    st.session_state.pop("version", None)

with st.sidebar:
    st.title("FitBot")
    st.caption(f"Treino recreativo · {settings.llm_provider.upper()}")
    st.subheader("O teu perfil")
    st.caption("Experimenta «Prefiro pesos livres e exercícios compostos», "
               "«Prioridade aos glúteos» ou «Inclui cardio em cada treino».")
    st.text(_profile(state.previous_profile or state.profile))
    if state.previous_profile:
        st.caption("A mostrar o perfil confirmado. Há uma proposta pendente.")
    if state.safety_blocked:
        st.warning(T["blocked"])
    if st.button("Nova conversa", use_container_width=True):
        st.session_state.reset_session = True
    if st.session_state.get("reset_session"):
        st.warning("Perdes o perfil, a conversa e as versões desta sessão.")
        st.button("Limpar e recomeçar", on_click=restart)
        if st.button("Manter conversa"):
            st.session_state.reset_session = False
            st.rerun()
    st.divider()
    st.caption("Os dados ficam na memória desta sessão. Recarregar a página pode apagá-los.")
    if settings.llm_provider == "openai":
        st.caption("O fornecedor configurado recebe mensagens e contexto do perfil.")
    debug = st.checkbox("Mostrar interpretação")

chat, week_column = st.columns([1, 1.15], gap="large")
with chat:
    st.subheader("Conversa")
    # Algumas versões do Streamlit ainda não expõem a opção de scroll automático.
    scroll = {"autoscroll": True} if "autoscroll" in signature(st.container).parameters else {}
    with st.container(height=610, border=True, key="chat_history", **scroll):
        if not state.history:
            st.write("**Como queres treinar?**")
            st.write("Diz-me o teu objetivo, onde vais treinar e quanto tempo tens. "
                     "Também podes começar só pelo objetivo.")
            for example in ("Quero criar um plano de treino", "Mostra exercícios de peito",
                            "O que significa hipertrofia?"):
                st.button(example, on_click=queue, args=(example,))
        for entry in state.history:
            with st.chat_message(entry.role):
                render_message(entry)
    if state.awaiting_confirmation:
        yes, no = st.columns(2)
        confirm_label = "Sim, apagar" if state.awaiting_confirmation == "reset" else "Sim, substituir"
        yes.button("Sim, adicionar" if state.addition else confirm_label,
                   on_click=queue, args=("Sim",), type="primary")
        no.button("Não, manter", on_click=queue, args=("Não",))
    elif state.replacement and state.replacement.suggestions:
        for i, eid in enumerate(state.replacement.suggestions, 1):
            st.button(f"{i} · Usar {bot.generator.by_id[eid].name.pt_PT}",
                      key=f"choose_{eid}", on_click=queue, args=(str(i),))
    typed = st.chat_input("Escreve a tua mensagem", key="draft", max_chars=1000)
    if typed:
        queue(typed)
        st.rerun()
    if debug and bot.last_nlu:
        st.caption(bot.nlu_source or "Resposta contextual")
        st.json(bot.last_nlu.model_dump(mode="json", exclude_defaults=True))

with week_column:
    st.subheader("Plano semanal")
    if not state.plan:
        with st.container(border=True):
            st.markdown("**A tua semana vai aparecer aqui.**")
            st.write("Quando terminares a conversa inicial, podes consultar os sete dias, "
                     "ver a técnica de cada exercício e escolher alternativas.")
            st.caption("Ainda falta indicar")
            for field in state.profile.missing_fields():
                st.write("• " + T["fields"].get(field, field).capitalize())
    else:
        versions = {state.plan.version: (state.plan, state.previous_profile or state.profile)}
        versions.update({rev.plan.version: (rev.plan, rev.profile) for rev in reversed(state.revisions)})
        selected = st.selectbox("Versão", list(versions), key="version",
                                format_func=lambda n: f"Versão {n}" + (" · atual" if n == state.plan.version else ""))
        current = selected == state.plan.version
        if not current:
            st.info("Versão anterior em modo de leitura. O chat atua sobre o plano atual.")
        editable = current and not (state.safety_blocked or state.awaiting_confirmation or state.previous_profile)
        render_week(*versions[selected], editable, show_interpretation=debug)
        if editable:
            st.button("Construir plano alternativo", on_click=queue, args=("Cria um plano alternativo",))
            st.button("Explicar escolhas", on_click=queue, args=("Explica o meu plano",))
        if editable and state.revisions:
            st.button("Desfazer última alteração", on_click=queue, args=("Desfaz",))
