"""
Compteurs persistants pour les modes increment / decrement de FMJ-Speed-Prompt Pro.

Ancien problème : dictionnaires globaux en mémoire ->
 - partagés entre toutes les instances du nœud dans le graphe ;
 - réinitialisés à chaque redémarrage de ComfyUI.

Correction :
 - état persisté dans csv/.fmj_counters.json (survit aux redémarrages) ;
 - clé préfixée par « counter_id » (widget du nœud) : deux instances du même
   nœud avec des counter_id différents ont des compteurs indépendants ;
 - thread-safe (lock) et écriture atomique (fichier temporaire + os.replace).
"""

import json
import os
import tempfile
import threading

STATE_FILE = os.path.join(os.path.dirname(__file__), "csv", ".fmj_counters.json")

_lock = threading.Lock()
_counters = None  # chargement paresseux


def _load():
    global _counters
    if _counters is None:
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            _counters = data if isinstance(data, dict) else {}
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            _counters = {}
    return _counters


def _save():
    folder = os.path.dirname(STATE_FILE)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(_counters, f, ensure_ascii=False)
        os.replace(tmp, STATE_FILE)  # écriture atomique
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def make_key(counter_id, widget_key):
    """Clé effective : « counter_id::cle » si un id est fourni, sinon la cle seule."""
    counter_id = (counter_id or "").strip()
    return f"{counter_id}::{widget_key}" if counter_id else widget_key


def step(key, length, direction):
    """Renvoie l'index choisi puis fait avancer le compteur (direction +1 ou -1).

    Le modulo Python reste positif même pour les compteurs négatifs :
    l'index est toujours valide, quel que soit l'historique.
    """
    with _lock:
        counters = _load()
        entry = counters.setdefault(key, {"inc": 0, "dec": None})
        if direction > 0:
            index = entry["inc"] % length
            entry["inc"] += 1
        else:
            if entry["dec"] is None:
                entry["dec"] = length - 1  # premier decrement : dernière ligne
            index = entry["dec"] % length
            entry["dec"] -= 1
        _save()
        return index


def reset(counter_id=""):
    """Remet à zéro les compteurs d'un seul counter_id (vide = compteurs partagés)."""
    counter_id = str(counter_id or "").strip()
    with _lock:
        counters = _load()
        prefix = f"{counter_id}::"
        for key in list(counters):
            mine = key.startswith(prefix) if counter_id else "::" not in key
            if mine:
                del counters[key]
        _save()
