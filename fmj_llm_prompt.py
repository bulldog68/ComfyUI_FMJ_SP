# ComfyUI_FMJ_SP/fmj_llm_prompt.py
"""
⚡ FMJ-LLM-Prompt : choisit UN prompt système dans les catégories « Prompt LLM… » de csv/
et le prépare pour le node 🦙 FMJ-llama.cpp Chat.

 - sections facultatives [META] (ignorée), [SYSTEM] et [USER] ;
 - variables {{original_prompt}}, {{aspect_ratio}}, {{width}}, {{height}}.
"""

import math
import os
import re

from . import fmj_csv_manager as csvm

NONE = "(aucun)"
ALL = "(toutes)"
CATEGORY_PREFIX = "prompt llm"
_STANDARD = ["1:1", "5:4", "4:3", "3:2", "16:9", "2:1", "21:9", "4:5", "3:4", "2:3", "9:16", "1:2", "9:21"]


def list_templates():
    """{libellé: texte} pour tous les prompts des catégories « Prompt LLM… »."""
    out = {}
    for cat in csvm.list_tree()["categories"]:
        if not cat["name"].lower().startswith(CATEGORY_PREFIX):
            continue
        for f in cat["files"]:
            base = f"{cat['name']} › {f['name']}"
            if len(f["lines"]) == 1:
                out[base] = f["lines"][0]
            else:
                for i, line in enumerate(f["lines"], 1):
                    out[f"{base} #{i} · {' '.join(line.split())[:40]}"] = line
    return out


def aspect_ratio(width, height):
    """'W:H' réduit (ou ratio courant le plus proche) ; 'auto' si une dimension vaut 0."""
    if width <= 0 or height <= 0:
        return "auto"
    g = math.gcd(width, height)
    w, h = width // g, height // g
    if w <= 32 and h <= 32:
        return f"{w}:{h}"

    def gap(label):
        a, b = map(int, label.split(":"))
        return abs(math.log((width / height) / (a / b)))

    best = min(_STANDARD, key=gap)
    return best if gap(best) <= 0.03 else f"{w}:{h}"


def split_sections(text):
    """(prompt système, gabarit utilisateur). Sans marqueur [SYSTEM], tout est système."""
    m = re.search(r"^[ \t]*\[SYSTEM\][ \t]*$", text, re.M)
    if not m:
        return text.strip(), ""
    rest = text[m.end():]
    u = re.search(r"^[ \t]*\[USER\][ \t]*$", rest, re.M)
    if not u:
        return rest.strip(), ""
    return rest[:u.start()].strip(), rest[u.end():].strip()


def render(text, idea, width, height):
    """Retourne (system_prompt, user_prompt)."""
    system, user = split_sections(text)
    values = {"original_prompt": idea, "aspect_ratio": aspect_ratio(width, height),
              "width": str(width), "height": str(height)}

    def fill(s):
        return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: values.get(m.group(1), m.group(0)), s)

    if not user:
        user_prompt = idea
    elif re.search(r"\{\{\s*original_prompt\s*\}\}", user):
        user_prompt = fill(user)
    else:
        user_prompt = f"{fill(user)}\n\n{idea}".strip()
    return fill(system), user_prompt


class FMJLLMPrompt:
    @classmethod
    def INPUT_TYPES(cls):
        labels = list(list_templates())
        categories = list(dict.fromkeys(label.split(" › ")[0] for label in labels))
        return {
            "required": {
                # la catégorie filtre la liste « template » (fait par le JavaScript)
                "category": ([ALL] + categories,),
                "template": ([NONE] + labels,),
                "width": ("INT", {"default": 0, "min": 0, "max": 16384}),
                "height": ("INT", {"default": 0, "min": 0, "max": 16384}),
            },
            # pas de zone de texte : une simple entrée à relier
            "optional": {"idea": ("STRING", {"forceInput": True})},
        }

    RETURN_TYPES = ("STRING", "STRING", "STRING")
    RETURN_NAMES = ("system_prompt", "user_prompt", "info")
    FUNCTION = "build"
    CATEGORY = "🌀FMJ/LLM"

    @classmethod
    def VALIDATE_INPUTS(cls, category, template):
        return True   # la liste peut avoir changé : l'erreur est expliquée à l'exécution

    @classmethod
    def IS_CHANGED(cls, category, template, width, height, idea=""):
        return f"{list_templates().get(template, '')}|{idea}|{width}|{height}"

    def build(self, category, template, width, height, idea=""):
        if template == NONE:
            return ("", idea, "Aucun gabarit sélectionné.")
        templates = list_templates()
        if template not in templates:
            raise RuntimeError(f"Gabarit « {template} » introuvable (fichier renommé ou modifié ?). "
                               "Appuyez sur R puis resélectionnez-le.")
        system, user = render(templates[template], idea, width, height)
        ratio = aspect_ratio(width, height)
        return (system, user, f"{template} | ratio {ratio} | système : {len(system)} caractères")
