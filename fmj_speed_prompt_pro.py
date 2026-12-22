"""
⚡ FMJ-Speed-Prompt Pro

Fonctions : disabled / random / increment / decrement / ligne précise pour chaque
CSV, extra_prompt, masquer les « disabled », Reset All, sortie debug_info, avec
en plus :
 - des catégories (sous-dossiers de csv/) ;
 - la création / suppression de catégories et de fichiers CSV depuis le node
   (bouton « 🛠 Gérer »), sans redémarrer ComfyUI ;
 - un filtre pour n'afficher qu'une catégorie.

Les choix de chaque CSV sont transmis au backend dans un seul champ texte JSON
(« selections ») tenu à jour par le JavaScript : la liste des CSV peut donc
changer sans que le schéma du node change.

Compteurs increment / decrement :
 - persistés dans csv/.fmj_counters.json (survivent aux redémarrages) ;
 - isolés par instance grâce au widget « counter_id » (voir fmj_counters.py).
"""

import json
import os
import random

from . import fmj_counters
from .fmj_csv_manager import resolve_key, read_lines

_MODES = ("disabled", "random", "increment", "decrement")


class FMJSpeedPromptPro:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "seed": ("INT", {"default": 0, "min": 0, "max": 0xffffffffffffffff}),
                "toggle_visibility": ("BOOLEAN", {"default": False, "label": "👁 Masquer disabled"}),
                "extra_prompt": ("STRING", {"multiline": False, "default": ""}),
                # Vide = compteurs partagés entre les instances du nœud (comportement
                # historique). Deux nœuds avec des counter_id différents ont des
                # compteurs increment/decrement indépendants, persistés entre
                # redémarrages.
                "counter_id": ("STRING", {"default": "", "label": "🔑 counter_id (vide = partagé)"}),
                # Rempli et masqué par le JavaScript : {"Catégorie/fichier": "random", ...}
                "selections": ("STRING", {"multiline": False, "default": "{}"}),
            }
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("prompt", "debug_info")
    FUNCTION = "generate_prompt"
    CATEGORY = "🌀FMJ"
    OUTPUT_NODE = True

    @classmethod
    def IS_CHANGED(cls, seed, toggle_visibility, extra_prompt, counter_id, selections):
        # increment / decrement doivent avancer à chaque exécution, même à seed fixe
        try:
            chosen = json.loads(selections)
            values = list(chosen.values())
        except Exception:
            chosen, values = {}, []
        if any(v in ("increment", "decrement") for v in values):
            return float("nan")
        # en mode random, un CSV modifié doit invalider le cache
        stamps = []
        for key, value in (chosen.items() if values else []):
            if value == "random":
                try:
                    stamps.append(f"{key}:{os.stat(resolve_key(key)).st_mtime_ns}")
                except Exception:
                    stamps.append(f"{key}:absent")
        return f"{seed}|{extra_prompt}|{selections}|{stamps}"

    def generate_prompt(self, seed, toggle_visibility, extra_prompt, counter_id, selections):
        rng = random.Random(seed)
        selected_prompts = []
        debug_lines = [f"Seed: {seed}", f"Visibility Toggle: {toggle_visibility}"]

        try:
            chosen = json.loads(selections) if selections else {}
            if not isinstance(chosen, dict):
                raise ValueError("objet JSON attendu")
        except Exception as e:
            chosen = {}
            debug_lines.append(f"⚠️ selections invalide : {e}")

        for key, value in chosen.items():
            if value == "disabled":
                debug_lines.append(f"{key}: disabled")
                continue

            if value in ("random", "increment", "decrement"):
                choices = self._load_choices(key)
                if choices is None:
                    selected_prompts.append(f"(erreur {value})")
                    debug_lines.append(f"{key}: fichier introuvable ou illisible [{value}]")
                    continue
                if not choices:
                    selected_prompts.append(f"(erreur {value})")
                    debug_lines.append(f"{key}: erreur {value}")
                    continue

                ckey = fmj_counters.make_key(counter_id, key)
                if value == "random":
                    choice = rng.choice(choices)
                    debug_lines.append(f"{key}: {choice} [random]")
                elif value == "increment":
                    index = fmj_counters.step(ckey, len(choices), +1)
                    choice = choices[index]
                    debug_lines.append(f"{key}: {choice} [increment #{index}]")
                else:  # decrement
                    index = fmj_counters.step(ckey, len(choices), -1)
                    choice = choices[index]
                    debug_lines.append(f"{key}: {choice} [decrement #{index}]")
                selected_prompts.append(choice)

            else:
                if value == "(vide)":
                    debug_lines.append(f"{key}: (vide)")
                    continue
                selected_prompts.append(value)
                debug_lines.append(f"{key}: {value} [manual]")

        if extra_prompt.strip():
            selected_prompts.append(extra_prompt.strip())

        final_prompt = ", ".join(p for p in selected_prompts if p and not p.startswith("⚠️"))
        return (final_prompt, "\n".join(debug_lines))

    @staticmethod
    def _load_choices(key):
        """Lignes du CSV désigné par la clé, ou None si introuvable / illisible."""
        try:
            return read_lines(resolve_key(key))
        except Exception:
            return None

