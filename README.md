# 🎯 FMJ-speed-Prompt — ComfyUI Node

Un nœud simple et rapide pour générer des prompts à partir de fichiers CSV.
<img width="1067" height="1225" alt="Capture d’écran du 2025-11-08 17-28-53" src="https://github.com/user-attachments/assets/7691b226-f8c8-40d2-84e0-5b799e7761a8" />


## ✨ Fonctionnalités

- Sélectionner des prompts depuis des fichiers `.csv`
- Ajouter un texte externe
- Randomiser les choix avec une seed
- Catégories désactivées par défaut
- Masquer les categories inutiles

## ⚡ Nouveau : FMJ-Speed-Prompt Pro (catégorie `🌀FMJ`)

Mêmes fonctions que FMJ-Speed-Prompt (disabled / random / increment / decrement / ligne précise par CSV, extra_prompt, masquer les « disabled », Reset All, sortie `debug_info`), plus :

- **Catégories** : un sous-dossier de `csv/` = une catégorie (les fichiers placés directement dans `csv/` forment la catégorie « Général »). Les menus sont nommés `Catégorie › fichier` et un filtre « Afficher » permet de n'en montrer qu'une.
- **Bouton « 🛠 Gérer catégories & CSV »** : créer / supprimer une catégorie, créer / supprimer un fichier CSV (nom + texte facultatif), sans redémarrer ComfyUI. À la création, vous choisissez comment le texte collé est découpé : **un seul prompt** (même sur plusieurs lignes), **une ligne = un prompt**, ou **blocs séparés par une ligne vide** (un compteur indique le nombre de prompts obtenu). Les nœuds du graphe se mettent à jour immédiatement.
- **✏️ Éditeur de CSV** : modifier le texte d'un prompt (multiligne possible), en ajouter, en supprimer, les réordonner (▲ ▼) et les filtrer, puis « 💾 Enregistrer » (ou Ctrl+S). L'écriture est atomique, l'ancienne version est conservée dans `csv/.trash/` (20 dernières), et l'enregistrement est refusé si le fichier a été modifié ailleurs entre-temps. Les lignes qui contiennent des virgules non protégées (colonnes supplémentaires, ignorées par le node) sont signalées : leurs colonnes sont conservées, avec un bouton pour les intégrer au prompt.
- **Suppressions sécurisées** : confirmation en deux clics, et les éléments sont déplacés dans `csv/.trash/` (récupérables à la main) au lieu d'être effacés.
- Bouton **🧩** sur un fichier : fusionne toutes ses lignes en un seul prompt (répare un prompt unique qui aurait été découpé ; l'original est conservé dans `csv/.trash/`).
- Bouton « 🔃 Recharger les CSV » après avoir modifié des fichiers à la main.
- `increment` / `decrement` avancent à chaque exécution, même avec un seed fixe.

## 🦙 Nouveau : FMJ-llama.cpp Chat (catégorie `🌀FMJ/LLM`)

Un nœud qui envoie un prompt (et éventuellement une image) à un **`llama-server`** (llama.cpp) via son API compatible OpenAI.
Installer en suivant les indication du depot: https://github.com/ggml-org/llama-install.sh

- Liste déroulante des modèles (`/v1/models`, compatible llama-swap), touche **R** pour rafraîchir
- Jusqu'à **4 entrées image** pour les modèles multimodaux (`llama-server ... --mmproj ...`), numérotées « Image 1 : », « Image 2 : »… dans la requête
- **Libération de la VRAM** : « Décharger l'ancien modèle » (activé par défaut) décharge l'ancien modèle quand vous en choisissez un autre ; « Vider la VRAM après » décharge le modèle dès que la réponse est reçue, pour laisser la place aux modèles d'image. Fonctionne avec `llama-server` en **mode routeur** (lancé sans `--model`) et avec **llama-swap** ; un `llama-server` mono-modèle ne peut pas être déchargé sans être arrêté (le node l'indique dans la sortie `vram_info`)
- **Entrées `width` / `height`** : quand les deux sont renseignées (connectables, par exemple depuis votre nœud de taille d'image), le node calcule le ratio (ex. `16:9`, `7:4 (≈ 16:9)`, valeur décimale, orientation, mégapixels) et ajoute une phrase au prompt, ou au prompt system, pour que le LLM adapte sa composition au format. La phrase est modifiable dans le réglage avancé `size_template` (variables `{width} {height} {ratio} {ratio_decimal} {orientation} {orientation_en} {megapixels}`). À 0, rien n'est ajouté.
- Prompt system / prompt connectables depuis d'autres nœuds
- Sorties `response` et `reasoning` (gpt-oss, etc.), aperçu du texte dans le nœud
- Adresse du serveur : `http://127.0.0.1:9931` par défaut (modifiable dans le nœud ; pour la liste des modèles : variable d'environnement `LLAMACPP_SERVER` ou `DEFAULT_SERVER` dans `llamacpp_chat.py`)
- Nécessite une version récente de ComfyUI (`comfy_api.latest`) ; sinon seul ce nœud est ignoré

## 📥 Installation

1. Cloner ce dépôt dans `ComfyUI/custom_nodes/`
2. Redémarrer ComfyUI
3. Trouver le nœud `✨ FMJ-speed-Prompt` dans la catégorie `FMJ`

## 🛠️ Comment ajouter un nouveau CSV ?

Ajoute simplement un fichier `.csv` dans le dossier `csv/`.  
→ Il apparaîtra automatiquement dans le nœud.

## 📌 Remarque

Ce nœud ne nécessite **aucune dépendance** et fonctionne avec **ComfyUI Manager**.

# 🎯 FMJ-speed-Prompt - ComfyUI Node

A simple and fast node to generate prompts from CSV files.

## ✨ Functionalities

- Select prompts from files
- Add an external text
- Randomize choices with a seed
- Categories disabled by default

## ⚡ New: FMJ-Speed-Prompt Pro (category `🌀FMJ`)

Same features as FMJ-Speed-Prompt, plus categories (sub-folders of `csv/`; files directly in `csv/` form the "Général" category) and a **🛠 manager** button to create/delete categories and CSV files without restarting ComfyUI. Deletions are confirmed with a double click and moved to `csv/.trash/`. A built-in **✏️ CSV editor** lets you edit, add, delete, reorder and filter prompts (atomic save, backup of the previous version, conflict detection).

## 🦙 New: FMJ-llama.cpp Chat (category `🌀FMJ/LLM`)

Sends a prompt (and optionally an image) to a **`llama-server`** (llama.cpp) through its OpenAI-compatible API: model dropdown (`/v1/models`), up to 4 image inputs for multimodal models (`--mmproj`), connectable system prompt / prompt, `response` / `reasoning` / `vram_info` outputs, `width` / `height` inputs (the aspect ratio is computed and sent to the LLM), and VRAM release (unload the previous model on model change, or empty the VRAM after generation; llama-server router mode or llama-swap). Requires a recent ComfyUI (`comfy_api.latest`); otherwise only this node is skipped.

## 📥Installation

1. Clone this deposit in 'ComfyUI/customenodes/-
2. Restarting ComfyUI
3. Find the FMJ-speed-Prompt node in the category "FMJ"

## 🛠️ How do I add a new CSV?

Simply add a file to the folder .csv/.  
It will automatically appear in the node.

"Note

This node does not require any dependency and works with "ComfyUI Manager".
