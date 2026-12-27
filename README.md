# ComfyUI FMJ SP

Quatres nœuds pour ComfyUI, sans dépendance Python à installer :

| Nœud | Catégorie | Rôle |
|---|---|---|
| ⚡ FMJ-Speed-Prompt Pro | `🌀FMJ` | Composer des prompts à partir de fichiers CSV |
| 🦙 FMJ-llama.cpp Chat | `🌀FMJ/LLM` | Interroger un LLM local (llama.cpp), avec images |
| ✨ FMJ-LLM-Studio | `🌀FMJ/LLM` | Interroger un LLM local (llama.cpp), avec images |
| ⚡ FMJ-LLM-Prompt | `🌀FMJ/LLM` | Composer des prompts à partir de fichiers CSV |

*English summary at the end.*

## Installation

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/bulldog68/ComfyUI_FMJ_SP.git
```

Redémarrez ComfyUI. Le nœud llama.cpp demande une version récente de ComfyUI (`comfy_api.latest`) ; sinon il est ignoré et l'autre nœud continue de fonctionner.

## ⚡ FMJ-Speed-Prompt Pro

- Un menu par CSV : `disabled`, `random`, `increment`, `decrement` ou une ligne précise ; texte libre avec `extra_prompt`.
- Catégories : un sous-dossier de `csv/` = une catégorie (la racine = « Général »), avec filtre « Afficher ».
- « 🛠 Gérer catégories & CSV » : créer, supprimer, fusionner (🧩) et **éditer** (✏️) les fichiers sans redémarrer.
- Suppressions et anciennes versions conservées dans `csv/.trash/`.
- Les compteurs `increment` / `decrement` survivent aux redémarrages ; « Reset All » les remet à zéro.
- « 🔃 Recharger les CSV » après une modification à la main.

Format : un prompt par ligne CSV, dans la première colonne. Mettez entre guillemets un prompt qui contient des virgules ou plusieurs lignes.

## ✨ FMJ-LLM-Studio

Tout en un : catégorie et prompt système, appel à llama.cpp (images comprises) et réponse affichée dans le nœud. Reliez votre idée à `idea` et des images si besoin. Sorties : `response`, `reasoning`, `info`, `system_prompt`, `user_prompt`. Les réglages rares sont sous « Advanced ».

## ⚡ FMJ-LLM-Prompt

Choisit **un** prompt système parmi les CSV des catégories dont le nom commence par « Prompt LLM ». Le menu « Catégorie » limite la liste à l’une d’elles.
Reliez `system_prompt` → `system_prompt` et `user_prompt` → `prompt` du nœud llama.cpp.
Variables reconnues : `{{original_prompt}}` (l’entrée `idea`, à relier à un nœud de texte), `{{aspect_ratio}}`, `{{width}}`, `{{height}}` ; sections `[META]` (ignorée), `[SYSTEM]`, `[USER]`.
Si vous renseignez `width` / `height` ici, laissez ceux du nœud llama.cpp à 0.

## 🦙 FMJ-llama.cpp Chat

Nécessite [llama.cpp](https://github.com/ggml-org/llama.cpp). Adresse par défaut : `http://127.0.0.1:9931` (modifiable dans le nœud, ou variable `LLAMACPP_SERVER`). Commencer par l'installer.

**Entrées principales** : `model`, `prompt`, `system_prompt`, `image` à `image_4`, `width` / `height` (le ratio est calculé et ajouté au prompt).

**Sorties** : `response`, `reasoning`, `info` (ce que le nœud a fait : relances, VRAM, alertes).

| Besoin | Réglage |
|---|---|
| Libérer la VRAM | `unload_previous`, `unload_after` (mode routeur, llama-swap, ou serveur lancé par le nœud) |
| Répondre sans réflexion | `disable_reasoning` (selon le modèle) |
| Modèle qui répète en boucle | `detect_repetition`, `dry_multiplier`, `repeat_penalty` |
| Contexte trop petit | `-c` plus grand côté serveur ; `auto_shrink_images` |
| Images | modèle multimodal (avec son `mmproj`), `image_max_side`, `max_images` |

### Démarrage automatique du serveur

1. Dans le dossier du nœud : `cp llama_server.example.json llama_server.json`
2. Adaptez la commande (chemin complet de `llama` ou `llama-server` : `type -P llama`).
3. Activez `auto_start_server` dans le nœud, ou mettez `"auto_start": true` dans le fichier.

| Clé | Rôle |
|---|---|
| `auto_start` | démarrer même si l'interrupteur du nœud est éteint |
| `model` | modèle utilisé quand le nœud est sur « auto » (mode routeur) |
| `default` | profil utilisé par défaut |
| `profiles` | commandes de lancement ; `--host` et `--port` sont ajoutés par le nœud |

Le journal du serveur est dans `llama_server.log`.

> **Sécurité.** La commande est lue uniquement dans `llama_server.json`, jamais dans un workflow. Ce fichier est propre à votre machine : ne le publiez pas et ne reprenez pas celui d'une autre personne sans le lire.

## English

Two ComfyUI nodes, no Python dependency. **FMJ-Speed-Prompt Pro** builds prompts from CSV files (categories = sub-folders of `csv/`, built-in manager and editor). **FMJ-llama.cpp Chat** queries a local llama.cpp server with up to 4 images, VRAM release, loop detection, context error handling and optional server auto-start: copy `llama_server.example.json` to `llama_server.json` (never commit it) and enable `auto_start_server`.
