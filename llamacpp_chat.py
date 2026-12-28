"""
FMJ — Node ComfyUI -> llama.cpp (llama-server) — schéma V3 (comfy_api.latest)

Fonctions :
  - Entrées width / height : le ratio de l'image à générer est calculé et transmis au LLM
  - Démarrage automatique de llama-server (commande dans llama_server.json)
  - Interrupteur « Réflexion désactivée » (reasoning / thinking)
  - Déchargement du modèle de la VRAM (au changement de modèle / après génération)
  - Jusqu'à 4 entrées image (modèles multimodaux, llama-server lancé avec --mmproj)
  - Liste déroulante des modèles (GET /v1/models)
  - Prompt system, prompt et tous les réglages sont des widgets qui acceptent
    aussi une connexion (tirer un lien depuis un autre node sur le widget)
  - Seed avec "control after generate" (fixed / increment / randomize)
  - Réglages rarement utilisés placés sous le bouton "Advanced"
  - Aperçu du texte généré directement dans le node (ui.PreviewText)
  - execute asynchrone : l'appel réseau ne bloque pas le serveur ComfyUI

Installation :
  Fait partie du dépôt ComfyUI_FMJ_SP (enregistré dans __init__.py).
  Le node apparaît dans : 🌀FMJ > LLM > 🦙 FMJ-llama.cpp Chat
  Nécessite une version récente de ComfyUI (module comfy_api.latest).

Liste des modèles :
  Récupérée via GET {serveur}/v1/models au chargement de ComfyUI (et à chaque
  rafraîchissement des nodes avec la touche "R"). Le serveur interrogé est
  DEFAULT_SERVER ci-dessous, ou la variable d'environnement LLAMACPP_SERVER.
"""

import asyncio
import base64
import io as _io
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
import wave

import numpy as np
from PIL import Image

from comfy_api.latest import io, ui

from .llamacpp_launcher import (DEFAULT_PROFILE, default_model, ensure_server, forced_auto_start,
                                owns_server, profile_names, stop_server)

DEFAULT_SERVER = os.environ.get("LLAMACPP_SERVER", "http://127.0.0.1:9931")
AUTO_MODEL = "(auto - modèle chargé)"
_MAX_SHRINK_ATTEMPTS = 3   # réductions automatiques d'images si le contexte est dépassé
_MIN_IMAGE_SIDE = 256
_MAX_LOOP_RETRIES = 2      # nouveaux essais si le modèle tourne en boucle (répétition)
# Consigne ajoutée quand des images accompagnent un texte (réglage « prompt_priority »)
_PRIORITY_NOTE = (
    "The image(s) above are reference material only. The user request below has priority: "
    "follow it, and when it conflicts with what the images show, the request wins. "
    "Use the images only for what the request does not specify. "
    "This note does not change the required output language or format.\n\nUSER REQUEST:\n")


# --------------------------------------------------------------------------- #
# Utilitaires (indépendants de ComfyUI)
# --------------------------------------------------------------------------- #
def _fetch_models(server_url, timeout=2):
    """Liste des modèles exposés par le serveur ([] si injoignable)."""
    try:
        req = urllib.request.Request(server_url.rstrip("/") + "/v1/models")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [m["id"] for m in data.get("data", []) if "id" in m]
    except Exception:
        return []


# --------------------------------------------------------------------------- #
# Déchargement des modèles (libération de la VRAM)
# --------------------------------------------------------------------------- #
# Dernier modèle demandé, par serveur : sert à décharger l'ancien quand on change de modèle.
_last_model = {}


def _http(method, url, payload=None, timeout=10):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    try:
        return json.loads(body) if body.strip() else {}
    except ValueError:
        return {}


def _router_entries(server):
    """Modèles d'un llama-server en mode routeur (GET /models avec un statut), sinon None."""
    try:
        data = _http("GET", server + "/models", timeout=5)
    except Exception:
        return None
    entries = data.get("data") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        return None
    for e in entries:
        if not (isinstance(e, dict) and isinstance(e.get("id"), str)
                and isinstance(e.get("status"), dict) and isinstance(e["status"].get("value"), str)):
            return None  # liste OpenAI classique (llama-server mono-modèle, llama-swap...)
    return entries


def _unload(server, only=None, except_model=None, timeout=60):
    """
    Décharge des modèles de la VRAM. Retourne un texte d'état ("" si rien à faire).
      - llama-server en mode routeur : POST /models/unload pour chaque modèle chargé
      - llama-swap                   : POST /api/models/unload[/<modèle>] (ou GET /unload, anciennes versions)
      - llama-server mono-modèle     : impossible (le modèle reste chargé tant que le serveur tourne)
    only         : ne décharger que ce modèle
    except_model : décharger tous les modèles chargés sauf celui-ci
    """
    server = server.rstrip("/")

    # 1) llama-server, mode routeur
    entries = _router_entries(server)
    if entries is not None:
        targets = [e["id"] for e in entries if e["status"]["value"] in ("loaded", "loading")]
        if except_model:
            targets = [t for t in targets if t != except_model]
        elif only:
            targets = [t for t in targets if t == only]
        done, errors = [], []
        for t in targets:
            try:
                _http("POST", server + "/models/unload", {"model": t}, timeout=timeout)
                done.append(t)
            except Exception as e:
                errors.append(f"{t} ({e})")
        out = []
        if done:
            out.append("déchargé : " + ", ".join(done))
        if errors:
            out.append("échec : " + ", ".join(errors))
        return " | ".join(out)

    # 2) llama-swap
    if except_model and not only:
        return ""  # llama-swap remplace lui-même le modèle actif lors d'un changement
    try:
        if only:
            _http("POST", f"{server}/api/models/unload/{urllib.parse.quote(only, safe='')}",
                  {}, timeout=timeout)
            return f"déchargé : {only}"
        _http("POST", server + "/api/models/unload", {}, timeout=timeout)
        return "tous les modèles déchargés (llama-swap)"
    except urllib.error.HTTPError as e:
        if e.code not in (404, 405):
            return f"échec du déchargement (HTTP {e.code})"
    except Exception as e:
        return f"échec du déchargement ({e})"

    # anciennes versions de llama-swap : GET /unload (tous les modèles)
    if not only:
        try:
            _http("GET", server + "/unload", timeout=timeout)
            return "tous les modèles déchargés (llama-swap)"
        except Exception:
            pass

    return ("⚠️ ce serveur ne permet pas de décharger le modèle (llama-server mono-modèle). "
            "Utilisez le mode routeur de llama-server (sans --model) ou llama-swap.")


# --------------------------------------------------------------------------- #
# Réflexion (reasoning / thinking)
# --------------------------------------------------------------------------- #
def _loaded_model_name(server):
    """Nom du modèle chargé, quand le serveur n'en expose qu'un seul (GET /v1/models)."""
    names = _fetch_models(server, timeout=3)
    return names[0] if len(names) == 1 else None


def _reasoning_off_fields(model_name):
    """
    Champs de requête qui demandent à llama-server de ne pas « réfléchir » avant de répondre.
      - chat_template_kwargs.enable_thinking = false : gabarits de type Qwen, etc.
      - thinking_budget_tokens = 0                   : plafond de tokens de réflexion
    gpt-oss ne peut pas désactiver sa réflexion : on demande son niveau le plus bas (« low »).
    Les serveurs ignorent les champs qu'ils ne connaissent pas.
    """
    fields = {"chat_template_kwargs": {"enable_thinking": False}, "thinking_budget_tokens": 0}
    if model_name and "gpt-oss" in model_name.lower():
        fields["chat_template_kwargs"]["reasoning_effort"] = "low"
        fields["reasoning_effort"] = "low"
    return fields


def _tensor_to_data_uri(img_tensor, max_side=1024, jpeg_quality=90):
    """Tenseur ComfyUI [H, W, C] (float 0..1) -> data URI JPEG."""
    arr = np.clip(255.0 * img_tensor.cpu().numpy(), 0, 255).astype(np.uint8)
    pil = Image.fromarray(arr)
    if pil.mode != "RGB":
        pil = pil.convert("RGB")

    if max_side > 0 and max(pil.size) > max_side:
        scale = max_side / max(pil.size)
        pil = pil.resize((max(1, int(pil.width * scale)),
                          max(1, int(pil.height * scale))), Image.LANCZOS)

    buf = _io.BytesIO()
    pil.save(buf, format="JPEG", quality=jpeg_quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


class ContextExceededError(RuntimeError):
    """Le prompt (texte + images) dépasse la fenêtre de contexte du serveur (HTTP 400)."""

    def __init__(self, n_prompt, n_ctx, raw="", during_generation=False, partial_chars=0):
        super().__init__(raw or f"prompt de {n_prompt} tokens > contexte de {n_ctx} tokens")
        self.n_prompt = n_prompt
        self.n_ctx = n_ctx
        # True : le prompt tenait, mais prompt + réponse ont rempli le contexte pendant la génération
        self.during_generation = during_generation
        self.partial_chars = partial_chars


def _is_context_overflow(err):
    """Reconnaît les messages de llama-server signalant un contexte plein (HTTP 400 ou 500, ou flux)."""
    msg = (err.get("message", "") if isinstance(err, dict) else str(err)).lower()
    return "context size has been exceeded" in msg or "exceeds the available context size" in msg


def _server_n_ctx(server, timeout=3):
    """Taille de contexte annoncée par le serveur (GET /props puis /slots), ou None si introuvable."""
    for path in ("/props", "/slots"):
        try:
            data = _http("GET", server.rstrip("/") + path, timeout=timeout)
        except Exception:
            continue
        candidates = []
        if isinstance(data, dict):
            candidates += [data.get("n_ctx"), (data.get("default_generation_settings") or {}).get("n_ctx")]
        elif isinstance(data, list):
            candidates += [d.get("n_ctx") for d in data if isinstance(d, dict)]
        for c in candidates:
            if isinstance(c, int) and c > 0:
                return c
    return None


def _context_help_generation(n_ctx, max_tokens, n_images, partial_chars):
    """Message d'aide : le contexte a été rempli PENDANT la génération (prompt + réponse trop longs)."""
    known = f" ({n_ctx} tokens)" if n_ctx else ""
    suggested = max(8192, (n_ctx or 4096) * 2)
    lines = [
        f"Le serveur llama.cpp a manqué de contexte pendant la génération : le prompt (texte + images) "
        f"plus la réponse (jusqu'à max_tokens = {max_tokens}) dépassent sa fenêtre de contexte{known}."
        + (f" Environ {partial_chars} caractères avaient déjà été produits." if partial_chars else ""),
        "Solutions :",
        f"  1. Agrandir le contexte au lancement de llama-server : -c {suggested} (ou plus). "
        "Vérifiez la valeur réellement appliquée avec http://<serveur>/slots.",
        "  2. Baisser max_tokens, ou raccourcir le prompt system / le prompt.",
    ]
    if n_images:
        lines.append(f"  3. Réduire les images ({n_images} envoyée(s)) : image_max_side plus bas, "
                     "moins d'images. Le réglage « auto_shrink_images » le fait automatiquement.")
    return "\n".join(lines)


def _context_help(n_prompt, n_ctx, max_tokens, n_images):
    """Message d'aide (en français) quand le contexte du serveur est trop petit."""
    needed = n_prompt + max_tokens
    suggested = -(-needed // 4096) * 4096    # multiple de 4096 supérieur ou égal
    lines = [
        f"Le prompt envoyé ({n_prompt} tokens) dépasse la fenêtre de contexte du serveur llama.cpp "
        f"({n_ctx} tokens).",
        "Solutions :",
        f"  1. Augmenter le contexte au lancement de llama-server : -c {suggested} au minimum "
        f"(le prompt + la réponse), de préférence avec de la marge, par exemple -c {suggested * 2}. "
        "Vérifiez la valeur réellement appliquée avec http://<serveur>/slots : elle peut être réduite "
        "automatiquement pour tenir en VRAM, ou divisée entre plusieurs slots (--parallel).",
        "  2. Raccourcir le prompt system ou le prompt.",
    ]
    if n_images:
        lines.append(
            f"  3. Réduire le nombre d'images ({n_images} envoyée(s)) ou leur taille (image_max_side) : "
            "selon le modèle, une image coûte de quelques centaines à plus d'un millier de tokens. "
            "Le réglage « auto_shrink_images » le fait automatiquement.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Détection des boucles de répétition
# --------------------------------------------------------------------------- #
def _find_loop_start(text, window=200, repeats=4, horizon=8000):
    """
    Index où commence une boucle de répétition à la fin du texte, ou -1 s'il n'y en a pas.
    Il y a boucle quand les `window` derniers caractères réapparaissent au moins `repeats` fois
    dans les `horizon` derniers caractères (une phrase ou un bloc répété sans fin).
    """
    if len(text) < window * repeats:
        return -1
    tail = text[-window:]
    if text[-horizon:].count(tail) < repeats:
        return -1
    return text.find(tail)   # première apparition du bloc répété


def _finalize(result, detect):
    """Complète le résultat : repère une boucle éventuelle et coupe le texte avant la répétition."""
    result.setdefault("looped", False)
    result.setdefault("loop_where", "")
    if detect and not result["looped"]:
        for key, label in (("content", "réponse"), ("reasoning", "réflexion")):
            if _find_loop_start(result[key]) >= 0:
                result["looped"], result["loop_where"] = True, label
                break
    if result["looped"]:
        key = "content" if result["loop_where"] == "réponse" else "reasoning"
        start = _find_loop_start(result[key])
        result["loop_chars"] = len(result[key])
        if start >= 0:
            result[key] = result[key][:start].rstrip()
    return result


def _read_response(resp, detect):
    """Lit la réponse de llama-server : flux SSE (interrompu dès qu'une boucle est détectée) ou JSON."""
    if "text/event-stream" not in (resp.headers.get("Content-Type") or ""):
        data = json.loads(resp.read().decode("utf-8"))
        choice = data["choices"][0]
        message = choice.get("message") or {}
        return _finalize({
            "content": message.get("content") or "",
            # gpt-oss et autres modèles « reasoning » : la réflexion est séparée
            "reasoning": message.get("reasoning_content") or message.get("reasoning") or "",
            "finish_reason": choice.get("finish_reason"),
        }, detect)

    content = reasoning = ""
    finish, looped, where = None, False, ""
    seen_c = seen_r = 0
    for raw in resp:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue
        chunk = line[5:].strip()
        if chunk == "[DONE]":
            break
        try:
            obj = json.loads(chunk)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("error") and not obj.get("choices"):
            if _is_context_overflow(obj["error"]):
                raise ContextExceededError(0, 0, str(obj["error"]), during_generation=True,
                                           partial_chars=len(content) + len(reasoning))
            raise RuntimeError(f"llama-server : {obj['error']}")
        choices = obj.get("choices") or [] if isinstance(obj, dict) else []
        if not choices:
            continue
        choice = choices[0]
        delta = choice.get("delta") or {}
        content += delta.get("content") or ""
        reasoning += delta.get("reasoning_content") or delta.get("reasoning") or ""
        if choice.get("finish_reason"):
            finish = choice["finish_reason"]
        if detect:
            if len(content) - seen_c >= 100:
                seen_c = len(content)
                if _find_loop_start(content) >= 0:
                    looped, where = True, "réponse"
                    break   # on ferme la connexion : le serveur arrête la génération
            if len(reasoning) - seen_r >= 100:
                seen_r = len(reasoning)
                if _find_loop_start(reasoning) >= 0:
                    looped, where = True, "réflexion"
                    break
    return _finalize({"content": content, "reasoning": reasoning, "finish_reason": finish,
                      "looped": looped, "loop_where": where}, detect)


def _escalate(payload, attempt):
    """Durcit l'anti-répétition pour un nouvel essai (nouvelle graine, pénalités plus fortes)."""
    payload["seed"] = (int(payload.get("seed", 0)) + 7919 * attempt) % 0xFFFFFFFF
    payload["repeat_penalty"] = round(max(payload.get("repeat_penalty", 1.0), 1.05 + 0.05 * attempt), 2)
    payload["dry_multiplier"] = round(max(payload.get("dry_multiplier", 0.0), 0.8 + 0.4 * (attempt - 1)), 2)
    return payload


def _chat_request(url, payload, timeout, has_image, detect_repetition=False):
    """Appel bloquant à llama-server (exécuté dans un thread). Retourne un dict normalisé."""
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return _read_response(resp, detect_repetition)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        if e.code in (400, 500):
            try:
                err = json.loads(body).get("error", {})
            except (ValueError, AttributeError):
                err = {}
            if isinstance(err, dict) and (err.get("type") == "exceed_context_size_error"
                                          or _is_context_overflow(err)):
                # 400 : le prompt seul dépasse le contexte ; 500 : le contexte s'est rempli en cours de route
                preflight = err.get("type") == "exceed_context_size_error" or e.code == 400
                raise ContextExceededError(int(err.get("n_prompt_tokens") or 0), int(err.get("n_ctx") or 0),
                                           body, during_generation=not preflight)
        hint = ""
        if has_image and e.code in (400, 500):
            hint = (" | Si vous envoyez une image, vérifiez que le modèle chargé est "
                    "multimodal et que llama-server a été lancé avec --mmproj.")
        raise RuntimeError(f"llama-server HTTP {e.code} : {body}{hint}")
    except urllib.error.URLError as e:
        raise RuntimeError(
            f"Impossible de joindre {url} ({e.reason}). "
            "Vérifiez que llama-server tourne (ou activez auto_start_server) et que l'URL/port sont corrects."
        )


# --------------------------------------------------------------------------- #
# Node V3
# --------------------------------------------------------------------------- #

# --------------------------------------------------------------------------- #
# Dimensions de l'image à générer -> ratio communiqué au LLM
# --------------------------------------------------------------------------- #
SIZE_IN_PROMPT = "prompt utilisateur"
SIZE_IN_SYSTEM = "prompt system"
DEFAULT_SIZE_TEMPLATE = ("Dimensions de l'image à générer : {width} × {height} px, "
                         "ratio {ratio}, largeur/hauteur = {ratio_decimal}, format {orientation}.")

# Ratios courants (paysage + portrait), pour indiquer le plus proche quand le ratio exact est atypique
_STANDARD = [(1, 1), (5, 4), (4, 3), (3, 2), (8, 5), (16, 9), (2, 1), (21, 9), (32, 9), (3, 1)]
_STANDARD = _STANDARD + [(b, a) for a, b in _STANDARD if a != b]


def _describe_size(width, height):
    """Ratio et orientation pour des dimensions en pixels (width, height > 0)."""
    w, h = int(width), int(height)
    g = math.gcd(w, h)
    rw, rh = w // g, h // g
    value = w / h

    # ratio standard le plus proche (écart relatif)
    std = min(_STANDARD, key=lambda ab: abs(math.log(value / (ab[0] / ab[1]))))
    std_label = f"{std[0]}:{std[1]}"
    std_gap = abs(value / (std[0] / std[1]) - 1)

    reduced_std = {(a // math.gcd(a, b), b // math.gcd(a, b)) for a, b in _STANDARD}
    if (rw, rh) in reduced_std:
        ratio = f"{rw}:{rh}"                                   # ex. 16:9
    elif rw <= 32 and rh <= 32:
        ratio = f"{rw}:{rh}" + (f" (≈ {std_label})" if std_gap <= 0.03 else "")
    elif std_gap <= 0.03:
        ratio = f"≈ {std_label}"
    else:
        ratio = f"{value:.2f}:1"

    if abs(w - h) <= 0.01 * max(w, h):
        orientation, orientation_en = "carré", "square"
    elif w > h:
        orientation, orientation_en = "paysage", "landscape"
    else:
        orientation, orientation_en = "portrait", "portrait"

    return {"width": w, "height": h, "ratio": ratio, "ratio_decimal": f"{value:.2f}",
            "orientation": orientation, "orientation_en": orientation_en,
            "megapixels": f"{w * h / 1_000_000:.2f}"}


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"   # placeholder inconnu : laissé tel quel


def _size_sentence(width, height, template):
    """Phrase décrivant les dimensions (vide si width/height ne sont pas tous deux > 0)."""
    try:
        w, h = int(width or 0), int(height or 0)
    except (TypeError, ValueError):
        return ""
    if w <= 0 or h <= 0:
        return ""
    info = _describe_size(w, h)
    try:
        return (template or DEFAULT_SIZE_TEMPLATE).format_map(_SafeDict(info)).strip()
    except (ValueError, IndexError, KeyError, AttributeError):
        return DEFAULT_SIZE_TEMPLATE.format_map(info)   # gabarit invalide (accolade isolée...)


def _audio_to_wav_b64(audio):
    """AUDIO ComfyUI -> (WAV mono 16 bits en base64, message d'information)."""
    rate = int(audio["sample_rate"])
    samples = audio["waveform"][0].detach().cpu().float().numpy()  # (canaux, échantillons)
    mono = samples.mean(axis=0)
    if mono.size == 0:
        return None, "⚠️ Audio vide : non envoyé."
    buffer = _io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((mono.clip(-1.0, 1.0) * 32767).astype("<i2").tobytes())
    return base64.b64encode(buffer.getvalue()).decode("ascii"), ""


class LlamaCppChat(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        models = [AUTO_MODEL] + _fetch_models(DEFAULT_SERVER)
        return io.Schema(
            node_id="FMJ_LlamaCppChat",
            display_name="🦙 FMJ-llama.cpp Chat",
            category="🌀FMJ/LLM",
            description=("Envoie un prompt (et éventuellement jusqu'à 4 images) à un "
                         "llama-server via l'API compatible OpenAI."),
            search_aliases=["llama", "llamacpp", "llama.cpp", "llm", "gguf", "vision", "chat"],
            inputs=[
                io.String.Input("server_url", default=DEFAULT_SERVER,
                                tooltip="Adresse de llama-server (ou llama-swap)."),
                io.Combo.Input("model", options=models, default=models[0],
                               tooltip="Modèle à utiliser. « auto » = modèle chargé "
                                       "par le serveur. Touche R pour rafraîchir la liste."),
                io.String.Input("prompt", multiline=True, default="",
                                tooltip="Message de l'utilisateur."),
                io.String.Input("system_prompt", multiline=True,
                                default="Réponds en français.",
                                tooltip="Prompt system. Peut aussi être connecté "
                                        "depuis un autre node."),
                io.Image.Input("image", optional=True,
                               tooltip="Image 1 à analyser (modèle multimodal requis)."),
                io.Image.Input("image_2", optional=True, tooltip="Image 2 (facultative)."),
                io.Image.Input("image_3", optional=True, tooltip="Image 3 (facultative)."),
                io.Image.Input("image_4", optional=True, tooltip="Image 4 (facultative)."),
                io.Int.Input("max_tokens", default=4096, min=1, max=32768,
                             tooltip="Longueur maximale de la réponse (réflexion incluse "
                                     "pour les modèles « reasoning »)."),
                io.Float.Input("temperature", default=0.7, min=0.0, max=2.0, step=0.05),
                io.Int.Input("seed", default=0, min=0, max=0xFFFFFFFF,
                             control_after_generate=io.ControlAfterGenerate.randomize,
                             tooltip="Graine de génération."),
                # --- Réglages avancés (masqués derrière le bouton « Advanced ») ---
                io.Float.Input("top_p", default=0.95, min=0.0, max=1.0, step=0.01,
                               advanced=True),
                io.Int.Input("timeout", default=300, min=5, max=3600, advanced=True,
                             tooltip="Délai maximum d'attente, en secondes."),
                io.Int.Input("image_max_side", default=1024, min=0, max=4096, step=64,
                             advanced=True,
                             tooltip="Plus grand côté de l'image avant envoi. "
                                     "0 = pas de redimensionnement."),
                io.Int.Input("max_images", default=4, min=1, max=16, advanced=True,
                             tooltip="Nombre total max d'images envoyées (toutes entrées "
                                     "et batchs confondus)."),
                io.Boolean.Input("label_images", default=True, advanced=True,
                                 tooltip="Avec plusieurs images, ajoute « Image 1 : », "
                                         "« Image 2 : »… avant chacune pour pouvoir y faire "
                                         "référence dans le prompt."),
                io.Boolean.Input("unload_previous", default=True,
                                 label_on="Décharger l'ancien modèle", label_off="Garder l'ancien modèle",
                                 tooltip="Quand vous changez de modèle, décharge l'ancien de la VRAM "
                                         "avant de charger le nouveau (llama-server en mode routeur "
                                         "ou llama-swap)."),
                io.Boolean.Input("unload_after", default=False,
                                 label_on="Vider la VRAM après", label_off="Garder en VRAM",
                                 tooltip="Décharge le modèle de la VRAM dès que la réponse est reçue, "
                                         "pour laisser toute la place aux modèles d'image. Le modèle "
                                         "est rechargé automatiquement à la prochaine exécution."),
                io.Boolean.Input("disable_reasoning", default=False,
                                 label_on="Réflexion désactivée", label_off="Réflexion selon le modèle",
                                 tooltip="Demande au modèle de répondre directement, sans phase de réflexion "
                                         "(plus rapide, aucun token dépensé en réflexion). Fonctionne avec les "
                                         "modèles dont le gabarit le permet (famille Qwen, etc.) ; gpt-oss ne "
                                         "peut pas la désactiver (niveau « low » demandé). Si le modèle réfléchit "
                                         "quand même, lancez llama-server avec --reasoning off."),
                io.Boolean.Input("auto_start_server", default=False,
                                 label_on="Démarrer le serveur si besoin", label_off="Serveur lancé à la main",
                                 tooltip="Si rien ne répond à server_url (serveur local), lance llama-server "
                                         "avec la commande du fichier llama_server.json, puis attend qu'il "
                                         "soit prêt."),
                io.Combo.Input("server_profile", options=profile_names(), default=DEFAULT_PROFILE,
                               tooltip="Profil de llama_server.json à lancer (modèle, options). Touche R "
                                       "pour rafraîchir la liste."),
                io.Int.Input("start_timeout", default=600, min=10, max=7200, advanced=True,
                             tooltip="Attente maximale du démarrage, en secondes. Le premier lancement peut "
                                     "télécharger le modèle."),
                io.Int.Input("width", default=0, min=0, max=16384, step=1,
                             tooltip="Largeur (px) de l'image à générer. Avec la hauteur, le ratio est "
                                     "calculé et transmis au LLM. 0 = non utilisée."),
                io.Int.Input("height", default=0, min=0, max=16384, step=1,
                             tooltip="Hauteur (px) de l'image à générer. 0 = non utilisée."),
                io.String.Input("size_template", multiline=True, default=DEFAULT_SIZE_TEMPLATE,
                                advanced=True,
                                tooltip="Phrase envoyée au LLM quand largeur et hauteur sont renseignées. "
                                        "Variables : {width} {height} {ratio} {ratio_decimal} "
                                        "{orientation} {orientation_en} {megapixels}."),
                io.Float.Input("repeat_penalty", default=1.0, min=1.0, max=2.0, step=0.01, advanced=True,
                               tooltip="Pénalité de répétition de llama.cpp (1.0 = désactivée). "
                                       "1.05 à 1.2 limite les boucles ; trop haut dégrade le texte "
                                       "(et le JSON)."),
                io.Float.Input("dry_multiplier", default=0.8, min=0.0, max=5.0, step=0.05, advanced=True,
                               tooltip="Sampler DRY de llama.cpp contre les phrases répétées en boucle "
                                       "(0 = désactivé, 0.8 = valeur recommandée). Il épargne la "
                                       "structure du JSON (guillemets, deux-points, retours à la ligne)."),
                io.Boolean.Input("detect_repetition", default=True, advanced=True,
                                 label_on="Couper les boucles de répétition",
                                 label_off="Ne pas surveiller",
                                 tooltip="Surveille la génération en direct : si le modèle répète le même "
                                         "bloc en boucle, la génération est arrêtée tout de suite et "
                                         "relancée (2 fois max) avec une anti-répétition plus forte."),
                io.Boolean.Input("auto_shrink_images", default=True, advanced=True,
                                 label_on="Réduire les images si contexte dépassé",
                                 label_off="Ne pas réduire les images",
                                 tooltip="Si le serveur refuse la requête parce que le contexte est trop "
                                         "petit, réessaie avec des images plus petites (jusqu'à 3 essais). "
                                         "Ne modifie jamais le texte."),
                io.Combo.Input("size_position", options=[SIZE_IN_PROMPT, SIZE_IN_SYSTEM],
                               default=SIZE_IN_PROMPT, advanced=True,
                               tooltip="Où ajouter la phrase des dimensions : à la fin du prompt "
                                       "utilisateur ou à la fin du prompt system."),
                # ajouté en dernier pour ne pas décaler les valeurs des workflows enregistrés
                io.Boolean.Input("prompt_priority", default=True,
                                 label_on="Le texte prime sur l'image",
                                 label_off="Image et texte à égalité",
                                 tooltip="Avec une image, demande au modèle de suivre d'abord votre texte "
                                         "et de n'utiliser l'image que comme référence."),
                io.Audio.Input("audio", optional=True,
                               tooltip="Audio à écouter (modèle acceptant le son, avec son mmproj)."),
                # en dernier pour ne pas décaler les valeurs des workflows enregistrés
                io.Int.Input("top_k", default=40, min=0, max=1000, advanced=True,
                             tooltip="Ne tire le mot suivant que parmi les k plus probables. "
                                     "40 = valeur de llama.cpp, 0 = désactivé."),
            ],
            outputs=[
                io.String.Output(display_name="response"),
                io.String.Output(display_name="reasoning"),
                io.String.Output(display_name="info"),
            ],
        )

    @classmethod
    def validate_inputs(cls, model, server_profile=None) -> bool:
        # La liste peut être périmée (serveur lancé après ComfyUI, modèle ajouté...) :
        # n'importe quel nom de modèle est accepté.
        return True

    @classmethod
    async def execute(cls, server_url, model, prompt, system_prompt, max_tokens,
                      temperature, seed, top_p, timeout, image_max_side, max_images,
                      label_images, unload_previous=True, unload_after=False,
                      width=0, height=0, size_template=DEFAULT_SIZE_TEMPLATE,
                      size_position=SIZE_IN_PROMPT, auto_shrink_images=True,
                      repeat_penalty=1.0, dry_multiplier=0.8, detect_repetition=True,
                      disable_reasoning=False, auto_start_server=False,
                      server_profile=DEFAULT_PROFILE, start_timeout=600, image=None, image_2=None, image_3=None,
                      image_4=None, prompt_priority=True, audio=None, top_k=40) -> io.NodeOutput:
        url = server_url.rstrip("/") + "/v1/chat/completions"

        # Dimensions de l'image à générer : phrase (avec le ratio calculé) ajoutée au prompt
        system_text, user_text = system_prompt or "", prompt
        size_text = _size_sentence(width, height, size_template)
        if size_text:
            if size_position == SIZE_IN_SYSTEM:
                system_text = f"{system_text.rstrip()}\n\n{size_text}" if system_text.strip() else size_text
            else:
                user_text = f"{prompt.rstrip()}\n\n{size_text}" if prompt.strip() else size_text

        # Toutes les images connectées (chacune peut être un batch), dans l'ordre 1 -> 4
        frames = []
        for img in (image, image_2, image_3, image_4):
            if img is not None:
                frames.extend(img[i] for i in range(img.shape[0]))
        frames = frames[:max_images]

        sound, audio_note = _audio_to_wav_b64(audio) if audio is not None else (None, "")

        def build_messages(side):
            msgs = []
            if system_text.strip():
                msgs.append({"role": "system", "content": system_text})
            if frames or sound:
                content = []
                for n, frame in enumerate(frames, start=1):
                    if label_images and len(frames) > 1:
                        content.append({"type": "text", "text": f"Image {n} :"})
                    content.append({"type": "image_url",
                                    "image_url": {"url": _tensor_to_data_uri(frame, side)}})
                # sans texte saisi, pas de consigne : l'image reste le sujet principal
                note = _PRIORITY_NOTE if frames and prompt_priority and prompt.strip() else ""
                if sound:
                    content.append({"type": "input_audio",
                                    "input_audio": {"data": sound, "format": "wav"}})
                content.append({"type": "text", "text": note + user_text})
                msgs.append({"role": "user", "content": content})
            else:
                msgs.append({"role": "user", "content": user_text})
            return msgs

        # Taille courante des images (0 = taille d'origine -> on part du plus grand côté réel)
        side_now = image_max_side
        if frames and side_now <= 0:
            side_now = max(max(int(f.shape[0]), int(f.shape[1])) for f in frames)

        payload = {
            "messages": build_messages(side_now if frames else 0),
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "seed": seed,
            # En flux (SSE), une boucle de répétition peut être coupée dès qu'elle apparaît
            "stream": bool(detect_repetition),
        }
        if repeat_penalty and repeat_penalty > 1.0:
            payload["repeat_penalty"] = repeat_penalty
        if dry_multiplier and dry_multiplier > 0:
            payload["dry_multiplier"] = dry_multiplier
        if model and model != AUTO_MODEL:
            payload["model"] = model

        info = [audio_note] if audio_note else []
        server = server_url.rstrip("/")
        specific_model = bool(model) and model != AUTO_MODEL

        # Démarrage de llama-server si rien ne répond (avant tout autre appel)
        # Interrupteur du node, ou "auto_start": true dans llama_server.json
        auto_start = bool(auto_start_server) or forced_auto_start()
        # interrupteur éteint : on ignore le profil enregistré dans le workflow (profil par défaut)
        profile = server_profile if auto_start_server else DEFAULT_PROFILE
        print(f"[llama.cpp Chat] démarrage automatique : {'oui' if auto_start else 'non'}")
        if auto_start:
            started = await asyncio.to_thread(ensure_server, server, profile, start_timeout)
            if started:
                info.append(started)

        # « auto » en mode routeur : le serveur exige un nom de modèle
        if not specific_model:
            entries = await asyncio.to_thread(_router_entries, server)
            if entries:
                loaded = [e["id"] for e in entries if e["status"]["value"] == "loaded"]
                chosen = loaded[0] if loaded else default_model()
                if not chosen:
                    raise RuntimeError(
                        "llama-server est en mode routeur : choisissez un modèle dans « model » (touche R "
                        "pour rafraîchir la liste), ou ajoutez \"model\": \"<nom>\" dans llama_server.json. "
                        "Modèles disponibles : " + ", ".join(e["id"] for e in entries))
                payload["model"] = chosen
                model, specific_model = chosen, True
                info.append(f"ℹ️ Modèle choisi automatiquement : {chosen}")

        # Désactivation de la réflexion
        reasoning_name = None
        if disable_reasoning:
            reasoning_name = model if specific_model else await asyncio.to_thread(_loaded_model_name, server)
            payload.update(_reasoning_off_fields(reasoning_name))
            if reasoning_name and "gpt-oss" in reasoning_name.lower():
                info.append("ℹ️ gpt-oss ne peut pas désactiver sa réflexion : le niveau « low » (le plus bas) "
                            "est demandé.")

        # Changement de modèle : on libère la VRAM de l'ancien avant de charger le nouveau
        if unload_previous and specific_model and _last_model.get(server) != model:
            result = await asyncio.to_thread(
                _unload, server, _last_model.get(server), model)
            if result:
                info.append(f"🔄 Changement de modèle : {result}")
        if specific_model:
            _last_model[server] = model

        try:
            attempt = loop_attempt = 0
            while True:
                try:
                    # Appel réseau dans un thread : ne bloque pas la boucle asyncio de ComfyUI
                    result = await asyncio.to_thread(
                        _chat_request, url, payload, timeout, bool(frames), detect_repetition)
                except ContextExceededError as e:
                    can_shrink = (frames and auto_shrink_images and attempt < _MAX_SHRINK_ATTEMPTS
                                  and side_now > _MIN_IMAGE_SIDE)
                    if not can_shrink:
                        if e.during_generation:
                            n_ctx = e.n_ctx or await asyncio.to_thread(_server_n_ctx, server)
                            raise RuntimeError(_context_help_generation(
                                n_ctx, max_tokens, len(frames), e.partial_chars)) from None
                        raise RuntimeError(
                            _context_help(e.n_prompt, e.n_ctx, max_tokens, len(frames))) from None
                    # Les tokens d'image croissent avec la surface : on réduit le côté en proportion
                    ratio = (0.9 * e.n_ctx / e.n_prompt) if e.n_prompt and e.n_ctx else 0.5
                    factor = min(0.8, max(0.4, ratio ** 0.5))
                    side_now = max(_MIN_IMAGE_SIDE, int(side_now * factor))
                    attempt += 1
                    payload["messages"] = build_messages(side_now)
                    if e.during_generation:
                        info.append("🖼️ Contexte du serveur épuisé pendant la génération : nouvel essai avec "
                                    f"des images de {side_now} px max (essai {attempt}).")
                    else:
                        info.append(f"🖼️ Contexte du serveur insuffisant ({e.n_prompt} > {e.n_ctx} tokens) : "
                                    f"nouvel essai avec des images de {side_now} px max (essai {attempt}).")
                    continue
                except RuntimeError as e:
                    # Modèle sans son ou sans vision : nouvel essai sans ce média, s'il reste un texte
                    if sound and prompt.strip() and "audio input is not supported" in str(e):
                        sound = None
                        info.append("⚠️ AUDIO IGNORÉ : ce modèle n'écoute pas le son. Choisissez un "
                                    "modèle audio (avec son mmproj).")
                    elif frames and prompt.strip() and "image input is not supported" in str(e):
                        info.append(f"⚠️ IMAGE IGNORÉE : ce modèle ne lit pas les images ({len(frames)} non "
                                    "prise(s) en compte). Choisissez un modèle multimodal.")
                        frames.clear()
                    else:
                        raise
                    payload["messages"] = build_messages(side_now if frames else 0)
                    continue

                # Boucle de répétition : on relance avec une anti-répétition plus forte
                if result["looped"] and loop_attempt < _MAX_LOOP_RETRIES:
                    loop_attempt += 1
                    _escalate(payload, loop_attempt)
                    info.append(
                        f"🔁 Boucle de répétition détectée dans la {result['loop_where']} "
                        f"(après {result.get('loop_chars', 0)} caractères) : nouvel essai {loop_attempt}/"
                        f"{_MAX_LOOP_RETRIES} avec repeat_penalty={payload['repeat_penalty']} et "
                        f"dry_multiplier={payload['dry_multiplier']}.")
                    continue
                break
        finally:
            # Vider la VRAM après la génération (même si la requête a échoué)
            if unload_after:
                freed = await asyncio.to_thread(_unload, server)
                # Serveur mono-modèle lancé par le node : on l'arrête (relancé à la prochaine exécution)
                if auto_start and freed.startswith("⚠️") and owns_server(server):
                    await asyncio.to_thread(stop_server, server)
                    freed = "serveur llama.cpp arrêté (il sera relancé à la prochaine exécution)"
                _last_model.pop(server, None)
                info.append(f"🧹 VRAM vidée après génération : {freed or 'aucun modèle chargé'}")

        text = (result["content"] or "").strip()
        reasoning = (result["reasoning"] or "").strip()

        if (disable_reasoning and reasoning
                and not (reasoning_name and "gpt-oss" in reasoning_name.lower())):
            info.append(
                f"⚠️ Le modèle a produit une réflexion ({len(reasoning)} caractères) malgré « Réflexion "
                "désactivée » : ce modèle ou cette version de llama-server ignore la demande par requête. "
                "Relancez llama-server avec --reasoning off (ou --reasoning-budget 0).")

        if result["looped"]:
            info.append(
                f"⚠️ Le modèle tourne encore en boucle (répétition dans la {result['loop_where']}) malgré "
                f"{loop_attempt} nouvel(s) essai(s) : le texte a été coupé avant la répétition et est "
                "probablement incomplet. Essayez un autre modèle, une température plus haute (0.8 à 1.0), "
                "un repeat_penalty de 1.1 à 1.2 ou un dry_multiplier plus élevé.")
        elif result.get("finish_reason") == "length":
            info.append(
                f"⚠️ Réponse tronquée : la limite max_tokens ({max_tokens}) a été atteinte. Augmentez "
                "max_tokens (les modèles « reasoning » dépensent aussi des tokens pour leur réflexion).")

        info_text = "\n".join(info)
        if info_text:
            print(f"[llama.cpp Chat] {info_text}")
        return io.NodeOutput(text, reasoning, info_text, ui=ui.PreviewText(text))
