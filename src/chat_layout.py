"""Apresentação das mensagens guardadas, incluindo planos de versões anteriores."""
from html import escape
import re

import streamlit as st

from src.dialogue.response_generator import T

HEADINGS = {"Resumo da semana", "Porque escolhi este plano", "Prioridades musculares",
            "Como escolhi os exercícios", "Ajustes na geração do plano"}
DAY = re.compile(r"(" + "|".join(map(re.escape, T["days"].values())) + r") \(cerca de (\d+) min\)")
STYLE = """
<style>
.fit-response{font-size:.96rem;line-height:1.55;overflow-wrap:anywhere}
.fit-response .fit-title{margin:1rem 0 .45rem;font-weight:700;font-size:1.05rem}
.fit-response .fit-title:first-child{margin-top:0}
.fit-response .fit-title span{font-size:.88rem;font-weight:400;opacity:.76}
.fit-response .fit-row{display:flex;flex-wrap:wrap;justify-content:space-between;
gap:.15rem .8rem;border-bottom:1px solid #8794a52e;padding:.48rem 0}
.fit-response .fit-row b{font-weight:600;flex:1 1 9rem}
.fit-response .fit-row span{font-variant-numeric:tabular-nums}
.fit-response .fit-prep{font-size:.86rem;padding:.55rem .75rem;margin:.5rem 0;
background:#709caa12;border-left:3px solid #41aa9e;border-radius:4px}
.fit-response .fit-muted{opacity:.8;font-size:.88rem;margin:.65rem 0}
.fit-response .fit-line{margin:.35rem 0}
</style>
"""


def render_message(entry):
    if entry.role != "assistant":
        st.text(entry.content)
        return
    lines = entry.content.splitlines()
    # Apresentar também as explicações guardadas antes da mudança de formato.
    if lines and lines[0].startswith("Escolhi a divisão de ") and "A cobertura mede" in lines[0]:
        intro, _, algorithm = lines[0].partition("Primeiro escolhi")
        lines = ["Resumo da semana", *re.split(r"(?<=\\.) ", intro.strip()),
                 "Como escolhi os exercícios", "Primeiro escolhi" + algorithm,
                 "Detalhes da geração", *["• " + item for item in lines[1:]]]
    if not any(DAY.fullmatch(line) or line in HEADINGS or "Dia de descanso" in line
               for line in lines):
        st.text(entry.content)
        return

    parts = [STYLE, '<div class="fit-response">']
    for raw in lines:
        line = escape(raw.strip())
        if not line:
            continue
        if match := DAY.fullmatch(raw):
            parts.append(f'<div class="fit-title">{escape(match[1])} '
                         f'<span> · {match[2]} min</span></div>')
        elif line in HEADINGS or line == "Detalhes da geração":
            parts.append(f'<div class="fit-title">{line}</div>')
        elif raw.startswith("  - ") and ": " in line:
            name, dose = line[2:].split(": ", 1)
            dose = dose.replace(" x ", " × ").replace(", descanso ", " · pausa ")
            parts.append(f'<div class="fit-row"><b>{name}</b><span>{dose}</span></div>')
        elif line.startswith("Aquecimento · "):
            detail = line.removeprefix("Aquecimento · ")
            parts.append(f'<div class="fit-prep"><b>Aquecimento</b> · {detail}</div>')
        elif "Dia de descanso" in line:
            parts.append(f'<div class="fit-muted">{line}</div>')
        elif " · " in line and not line.startswith("•"):
            label, value = line.split(" · ", 1)
            parts.append(f'<div class="fit-line"><b>{label}</b> · {value}</div>')
        elif " — " in line and not line.startswith("•"):
            muscle, volume = line.split(" — ", 1)
            parts.append(f'<div class="fit-row"><b>{muscle}</b><span>{volume}</span></div>')
        else:
            parts.append(f'<div class="fit-line">{line}</div>')
    st.html("".join(parts) + "</div>")
