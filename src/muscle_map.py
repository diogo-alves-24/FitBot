"""Mapa vetorial local. Cada caminho representa uma metade do corpo."""
from html import escape

from src.dialogue.response_generator import MUSCLES

# Coordenadas relativas à linha média. A outra metade é refletida no SVG.
BODY = """M0 5 Q18 4 17 24 L15 34 10 41 11 49
L36 58 Q56 58 57 81 L64 113 Q75 129 79 160
L86 172 87 188 83 195 76 189 72 177 69 182 67 178 69 163
Q56 142 54 127 L42 100 37 92 30 126 36 151
Q45 173 39 212 L31 257 Q29 266 32 278 Q37 299 24 335
L24 346 34 358 Q35 364 13 362 L9 353 10 337
Q1 299 7 277 L7 255 3 216 0 187 Z"""

ARM = "M56 119 Q69 123 77 161 L70 164 Q55 139 56 119Z"
CALF = "M18 275 Q23 267 29 274 Q36 294 23 320 L20 305 16 314 Q6 302 10 280Z"
FRONT = {
    "side_delts": "M40 60 Q55 61 56 81 L49 77 Q47 68 40 60Z",
    "front_delts": "M25 57 Q45 57 49 79 L38 83 Q39 68 25 57Z",
    "chest": "M2 66 Q19 56 30 64 Q38 72 37 86 Q27 101 3 93Z",
    "biceps": "M41 84 L54 80 Q64 101 60 116 L54 117 Q43 106 41 84Z",
    "forearms": ARM,
    "abs": """M2 98 L17 98 18 111 2 110Z M2 113 L18 114 17 126 2 125Z
              M2 128 L17 129 15 141 2 141Z M2 144 L15 144 7 163 2 165Z""",
    "obliques": "M20 99 L35 91 28 126 32 144 16 153 20 130Z",
    "abductors": "M33 147 Q42 166 39 189 L31 173 25 158Z",
    "adductors": "M3 172 L20 159 14 188 7 220Z",
    "quads": """M22 161 Q41 184 37 210 L29 248 23 242 16 254 9 246
                Q8 232 14 215Z M23 176 L24 225 31 200Z""",
    "calves": "M27 274 Q36 294 23 324 L20 304Z M11 276 L15 310 Q5 299 11 276Z",
}
BACK = {
    "upper_back": "M1 43 L10 46 12 51 35 59 23 71 33 82 16 94 2 114Z",
    "rear_delts": "M36 60 Q53 58 56 80 L40 77 26 70Z",
    "triceps": "M40 80 L55 83 Q62 96 61 114 L55 118 48 106Z",
    "forearms": ARM,
    "lats": "M35 83 L30 115 12 139 6 113 18 96Z",
    "lower_back": "M2 116 L10 141 24 149 5 159 2 156Z",
    "abductors": "M30 134 L36 155 28 151 16 144Z",
    "glutes": "M2 162 Q24 141 35 160 Q45 183 30 189 Q11 193 2 181Z",
    "hamstrings": "M5 187 Q21 197 38 187 Q38 222 29 253 L21 232 12 253Z",
    "calves": CALF,
}


def muscle_map(direct_sets):
    peak = max(direct_sets.values(), default=0) or 1
    colors = ["#384659", "#a3e6d6", "#51cbb9", "#20a99f", "#087571"]

    def figure(offset, paths, label):
        shapes = [f'<g transform="translate({offset} 0)">',
                  f'<text y="385" text-anchor="middle">{label}</text>']
        for scale in (1, -1):
            shapes.append(f'<path fill="#243042" transform="scale({scale} 1)" d="{BODY}"/>')
        for key, path in paths.items():
            n = direct_sets.get(key, 0)
            color = colors[1 + (4 * n - 1) // peak if n else 0]
            count = "1 série direta" if n == 1 else f"{n} séries diretas"
            title = escape(f"{MUSCLES[key]} · {count}")
            shapes.append(f'<g tabindex="0" role="img" aria-label="{title}" '
                          f'data-key="{key}" fill="{color}" stroke="#131d2b" stroke-width="1.1">'
                          f'<path d="{path}"/><path transform="scale(-1 1)" d="{path}"/></g>')
        return "".join(shapes) + "</g>"

    return """<!doctype html><html lang="pt-PT"><meta charset="utf-8">
<style>
*{box-sizing:border-box}body{margin:0;font:14px system-ui,sans-serif}
main{border-radius:16px;background:#131d2b;color:#e6edf6;text-align:center;padding:12px 4px}
output{display:block;color:#a3e6d6;font-weight:600;line-height:24px}
svg{display:block;width:100%;height:380px;margin:4px auto;max-width:480px}
text{fill:#c5d0df;font:13px system-ui,sans-serif}
[data-key]{cursor:pointer;outline:none}
[data-key].active,[data-key]:focus-visible{fill:#ffbc74;stroke:#fff;stroke-width:1.6}
footer{display:flex;align-items:center;justify-content:center;gap:8px;
font-size:12px;color:#c5d0df;margin-top:8px}
i{height:9px;width:24px;border-radius:3px;display:inline-block}
</style><main><output aria-live="polite">Seleciona um músculo</output>
<svg viewBox="0 0 412 398" aria-label="Séries diretas por músculo">""" + (
        figure(105, FRONT, "Frente") + figure(307, BACK, "Costas")
        + '</svg><footer>0 ' + ''.join(f'<i style="background:{c}"></i>' for c in colors)
        + f' {max(direct_sets.values(), default=0)} séries</footer>'
    ) + """</main><script>
const out=document.querySelector('output'), regions=document.querySelectorAll('[data-key]');
function show(region){
  out.textContent=region ? region.getAttribute('aria-label') : 'Seleciona um músculo';
  regions.forEach(el=>el.classList.toggle('active',!!region && el.dataset.key===region.dataset.key));
}
regions.forEach(el=>{
  for(const event of ['pointerenter','focus','click']) el.addEventListener(event,()=>show(el));
  el.addEventListener('pointerleave',e=>{if(e.pointerType==='mouse') show(null)});
  el.addEventListener('blur',()=>show(null));
});
</script></html>"""
