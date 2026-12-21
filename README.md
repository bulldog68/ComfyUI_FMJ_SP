# 🎯 FMJ-Speed-Prompt Pro — ComfyUI Node

Un nœud simple et rapide pour générer des prompts à partir de fichiers CSV,
avec catégories, éditeur intégré et gestion sans redémarrage.

## ✨ Fonctionnalités

- Sélectionner des prompts depuis des fichiers `.csv`
- Ajouter un texte externe (`extra_prompt`)
- Randomiser les choix avec une seed
- Modes `increment` / `decrement` qui avancent à chaque exécution, même à seed fixe
- Masquer les catégories inutiles et les « disabled »
- Catégories : un sous-dossier de `csv/` = une catégorie (les fichiers à la racine
  forment la catégorie « Général ») ; menus nommés `Catégorie › fichier` et filtre
  « Afficher » pour n'en montrer qu'une
- Bouton « 🛠 Gérer catégories & CSV » : créer / supprimer une catégorie ou un
  fichier CSV sans redémarrer ComfyUI, avec choix du découpage du texte collé
  (1 prompt, 1 ligne = 1 prompt, blocs séparés par une ligne vide)
- ✏️ Éditeur de CSV : modifier, ajouter, supprimer, réordonner (▲ ▼) et filtrer
  les prompts ; écriture atomique, sauvegarde de l'ancienne version dans
  `csv/.trash/` (20 dernières), refus d'écraser une modification externe
- Suppressions sécurisées : confirmation en deux clics, déplacement dans
  `csv/.trash/` (récupérables à la main)
- Bouton 🧩 : fusionner toutes les lignes d'un CSV en un seul prompt
- Bouton « 🔃 Recharger les CSV » après modification manuelle des fichiers

## 🔢 Compteurs increment / decrement

- Les compteurs sont **persistés** dans `csv/.fmj_counters.json` : ils survivent
  aux redémarrages de ComfyUI.
- Par défaut ils sont partagés entre toutes les instances du nœud. Renseignez
  le widget **`counter_id`** (par ex. `A`, `B`…) pour que deux instances
  avancent indépendamment.
- Le bouton « 🔄 Reset All » remet les sélections à `disabled` **et** purge les
  compteurs du `counter_id` de ce nœud (vide = compteurs partagés).

## 🦙 Node FMJ-llama.cpp Chat (catégorie `🌀FMJ/LLM`)

Un nœud qui envoie un prompt (et éventuellement une image) à un `llama-server`
(llama.cpp) via son API compatible OpenAI. Installation du serveur :
https://github.com/ggml-org/llama-install.sh

- Liste déroulante des modèles (`/v1/models`, compatible llama-swap), touche R
  pour rafraîchir
- Jusqu'à 4 entrées image pour les modèles multimodaux (`--mmproj`)
- Libération de la VRAM : déchargement de l'ancien modèle au changement, ou
  vidage de la VRAM après génération (mode routeur / llama-swap ; sortie
  `info`)
- Entrées `width` / `height` : calcul du ratio et ajout d'une phrase au prompt
  (modulable via `size_template`) pour adapter la composition au format
- Prompt system / prompt connectables ; sorties `response` et `reasoning`
- Adresse du serveur : `http://127.0.0.1:9931` par défaut (modifiable dans le
  nœud ; `LLAMACPP_SERVER` ou `DEFAULT_SERVER` dans `llamacpp_chat.py`)
- Nécessite une version récente de ComfyUI (`comfy_api.latest`) ; sinon seul ce
  nœud est ignoré

## 📥 Installation

1. Cloner ce dépôt dans `ComfyUI/custom_nodes/`
2. Redémarrer ComfyUI
3. Trouver le nœud `⚡ FMJ-Speed-Prompt Pro` dans la catégorie `🌀FMJ`

## 🛠️ Comment ajouter un nouveau CSV ?

Ajoutez simplement un fichier `.csv` dans le dossier `csv/` (ou dans un
sous-dossier = catégorie), ou utilisez le bouton « 🛠 Gérer catégories & CSV »
du nœud — il apparaîtra automatiquement.

## 📌 Remarque

Ce nœud ne nécessite **aucune dépendance** et fonctionne avec **ComfyUI Manager**.

---

# 🎯 FMJ-Speed-Prompt Pro — ComfyUI Node (English)

A simple and fast node to generate prompts from CSV files, with categories,
a built-in editor and no-restart management.

## ✨ Features

- Select prompts from `.csv` files
- Add an external text (`extra_prompt`)
- Randomize choices with a seed
- `increment` / `decrement` modes that advance on every run, even with a fixed
  seed (counters are persisted in `csv/.fmj_counters.json` and can be isolated
  per node instance with the `counter_id` widget)
- Categories = sub-folders of `csv/`; hide unused categories and "disabled" rows
- 🛠 Manager button: create/delete categories and CSV files without restarting
  ComfyUI, with a choice of how pasted text is split into prompts
- ✏️ Built-in CSV editor (edit / add / delete / reorder / filter prompts) with
  atomic saves, backups in `csv/.trash/` and conflict detection
- Safe deletions (two-click confirmation, moved to `csv/.trash/`)
- 🧩 Merge all rows of a CSV into a single prompt
- 🔃 Reload CSVs after manual edits

## 🦙 FMJ-llama.cpp Chat node (category `🌀FMJ/LLM`)

Sends a prompt (and optionally images) to a `llama-server` (llama.cpp) through
its OpenAI-compatible API: model dropdown (`/v1/models`, llama-swap
compatible), up to 4 image inputs for multimodal models (`--mmproj`), VRAM
release (unload previous model / empty VRAM after generation), connectable
system prompt and prompt, `response` / `reasoning` / `info` outputs, and
`width` / `height` inputs that append an aspect-ratio sentence to the prompt.
Server address: `http://127.0.0.1:9931` by default. Requires a recent ComfyUI
(`comfy_api.latest`); otherwise only this node is skipped.

## 📥 Installation

1. Clone this repository into `ComfyUI/custom_nodes/`
2. Restart ComfyUI
3. Find the node `⚡ FMJ-Speed-Prompt Pro` in the `🌀FMJ` category

## 🛠️ How do I add a new CSV?

Simply add a `.csv` file to the `csv/` folder (or a sub-folder = category), or
use the node's "🛠 Manage categories & CSVs" button. It will appear
automatically.

## 📌 Note

This node has **no dependencies** and works with **ComfyUI Manager**.
