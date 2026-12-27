# ComfyUI_FMJ_SP/__init__.py
from .fmj_speed_prompt_pro import FMJSpeedPromptPro

NODE_CLASS_MAPPINGS = {
    "FMJ_SpeedPromptPro": FMJSpeedPromptPro
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "FMJ_SpeedPromptPro": "⚡ FMJ-Speed-Prompt Pro"
}

# --- Node llama.cpp (schéma V3) ---------------------------------------------
# ComfyUI ne charge qu'un seul style par dépôt : NODE_CLASS_MAPPINGS (V1) est
# prioritaire sur comfy_entrypoint (V3). Le node V3 est donc enregistré ici, de
# la même façon que le chargeur de ComfyUI le fait pour un node V3.
# Si ComfyUI est trop ancien (pas de comfy_api.latest), seul ce node est ignoré :
# FMJ-Speed-Prompt Pro continue de fonctionner normalement.
try:
    from .llamacpp_chat import LlamaCppChat

    _schema = LlamaCppChat.GET_SCHEMA()
    NODE_CLASS_MAPPINGS[_schema.node_id] = LlamaCppChat
    NODE_DISPLAY_NAME_MAPPINGS[_schema.node_id] = _schema.display_name
except Exception as _e:
    print(f"[ComfyUI_FMJ_SP] Node llama.cpp non chargé ({_e}). "
          "Mettez ComfyUI à jour (comfy_api.latest requis).")

# --- ✨ FMJ-LLM-Studio (prompt + llama.cpp + aperçu en un seul nœud) ---
try:
    from .fmj_llm_studio import FMJLLMStudio

    FMJLLMStudio.GET_SCHEMA()
    NODE_CLASS_MAPPINGS["FMJ_LLMStudio"] = FMJLLMStudio
    NODE_DISPLAY_NAME_MAPPINGS["FMJ_LLMStudio"] = "✨ FMJ-LLM-Studio"
except Exception as _e:
    print(f"[ComfyUI_FMJ_SP] Node FMJ-LLM-Studio non chargé ({_e}).")

# --- ⚡ FMJ-LLM-Prompt (un prompt système pour le node llama.cpp) ---
from .fmj_llm_prompt import FMJLLMPrompt

NODE_CLASS_MAPPINGS["FMJ_LLMPrompt"] = FMJLLMPrompt
NODE_DISPLAY_NAME_MAPPINGS["FMJ_LLMPrompt"] = "⚡ FMJ-LLM-Prompt"

# Routes HTTP utilisées par l'interface du node (liste / création / suppression)
try:
    from server import PromptServer
    from .fmj_csv_manager import register_routes

    register_routes(PromptServer.instance.routes)
except Exception as _e:
    print(f"[ComfyUI_FMJ_SP] Routes de gestion des CSV non enregistrées ({_e}).")

WEB_DIRECTORY = "./js"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

