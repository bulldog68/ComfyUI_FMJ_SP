# ComfyUI_FMJ_SP/fmj_llm_studio.py
"""
✨ FMJ-LLM-Studio : FMJ-LLM-Prompt + FMJ-llama.cpp Chat + aperçu du texte, en un seul nœud.

Le code des deux nœuds est réutilisé tel quel : toute correction faite chez eux profite à celui-ci.
"""

from comfy_api.latest import io, ui

from .fmj_llm_prompt import ALL, NONE, FMJLLMPrompt, list_templates, split_sections
from .llamacpp_chat import LlamaCppChat

# Réglages rarement modifiés : rangés sous « Advanced » pour garder un nœud compact
_ADVANCED = {"server_url", "top_p", "timeout", "image_max_side", "max_images", "label_images",
             "unload_previous", "auto_start_server", "server_profile", "start_timeout", "size_template"}


class FMJLLMStudio(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        base = LlamaCppChat.define_schema()
        inherited = [i for i in base.inputs if i.id not in ("prompt", "system_prompt", "width", "height")]
        size = [i for i in base.inputs if i.id in ("width", "height")]
        for i in inherited:
            if i.id in _ADVANCED:
                i.advanced = True

        labels = list(list_templates())
        categories = list(dict.fromkeys(label.split(" › ")[0] for label in labels))
        own = [
            io.Combo.Input("category", options=[ALL] + categories, default=ALL),
            io.Combo.Input("template", options=[NONE] + labels, default=NONE,
                           tooltip="Prompt système. « (aucun) » : seule l'idée est envoyée."),
            io.String.Input("idea", optional=True, force_input=True,
                            tooltip="Votre idée / demande (à relier)."),
        ]
        return io.Schema(
            node_id="FMJ_LLMStudio",
            display_name="✨ FMJ-LLM-Studio",
            category="🌀FMJ/LLM",
            description="Choix du prompt système, appel à llama.cpp et aperçu de la réponse.",
            inputs=own + size + inherited,
            outputs=[
                io.String.Output(display_name="response"),
                io.String.Output(display_name="reasoning"),
                io.String.Output(display_name="info"),
                io.String.Output(display_name="system_prompt"),
                io.String.Output(display_name="user_prompt"),
            ],
        )

    @classmethod
    def validate_inputs(cls, category, template, model, server_profile=None) -> bool:
        return True   # listes éventuellement périmées : les erreurs sont expliquées à l'exécution

    @classmethod
    async def execute(cls, category, template, width=0, height=0, idea="", **llama) -> io.NodeOutput:
        system, user, _ = FMJLLMPrompt().build(category, template, width, height, idea or "")

        # Si le gabarit place déjà {{aspect_ratio}}, on n'ajoute pas en plus la phrase des dimensions
        raw = list_templates().get(template, "")
        in_template = "{{aspect_ratio}}" in "".join(split_sections(raw))
        chat = await LlamaCppChat.execute(
            prompt=user, system_prompt=system,
            width=0 if in_template else width, height=0 if in_template else height, **llama)

        response, reasoning, info = chat.args
        shown = f"{response}\n\n──── info ────\n{info}" if info else response
        return io.NodeOutput(response, reasoning, info, system, user, ui=ui.PreviewText(shown))
