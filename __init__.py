# ComfyUI_FMJ_SP/__init__.py
from .fmj_speed_prompt import FMJSpeedPrompt

NODE_CLASS_MAPPINGS = {
    "✨ FMJ-speed-Prompt": FMJSpeedPrompt
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "✨ FMJ-speed-Prompt": "⚡ FMJ-Speed-Prompt"
}

# --- Node llama.cpp (schéma V3) ---------------------------------------------
# ComfyUI ne charge qu'un seul style par dépôt : NODE_CLASS_MAPPINGS (V1) est
# prioritaire sur comfy_entrypoint (V3). Le node V3 est donc enregistré ici, de
# la même façon que le chargeur de ComfyUI le fait pour un node V3.
# Si ComfyUI est trop ancien (pas de comfy_api.latest), seul ce node est ignoré :
# FMJ-speed-Prompt continue de fonctionner normalement.
try:
    from .llamacpp_chat import LlamaCppChat

    _schema = LlamaCppChat.GET_SCHEMA()
    NODE_CLASS_MAPPINGS[_schema.node_id] = LlamaCppChat
    NODE_DISPLAY_NAME_MAPPINGS[_schema.node_id] = _schema.display_name
except Exception as _e:
    print(f"[ComfyUI_FMJ_SP] Node llama.cpp non chargé ({_e}). "
          "Mettez ComfyUI à jour (comfy_api.latest requis).")

# --- ⚡ FMJ-Speed-Prompt Pro (catégories + gestion des CSV depuis le node) ---
from .fmj_speed_prompt_pro import FMJSpeedPromptPro

NODE_CLASS_MAPPINGS["FMJ_SpeedPromptPro"] = FMJSpeedPromptPro
NODE_DISPLAY_NAME_MAPPINGS["FMJ_SpeedPromptPro"] = "⚡ FMJ-Speed-Prompt Pro"

# Routes HTTP utilisées par l'interface du node (liste / création / suppression)
try:
    from server import PromptServer
    from .fmj_csv_manager import register_routes

    register_routes(PromptServer.instance.routes)
except Exception as _e:
    print(f"[ComfyUI_FMJ_SP] Routes de gestion des CSV non enregistrées ({_e}).")

WEB_DIRECTORY = "./js"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
