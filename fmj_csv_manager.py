# ComfyUI_FMJ_SP/fmj_csv_manager.py
"""
Gestion des catégories et des fichiers CSV de FMJ-Speed-Prompt Pro.

Organisation du dossier csv/ :
  csv/*.csv              -> catégorie virtuelle « Général » (les fichiers historiques)
  csv/<Catégorie>/*.csv  -> une catégorie = un sous-dossier
  csv/.trash/            -> corbeille : rien n'est supprimé définitivement

Les suppressions déplacent les éléments dans csv/.trash/ (récupérables à la main).
Les noms sont validés strictement (pas de « .. », de séparateur de chemin, etc.).
"""

import csv
import hashlib
import io
import os
import re
import shutil
import time

CSV_ROOT = os.path.join(os.path.dirname(__file__), "csv")
ROOT_CATEGORY = "Général"   # catégorie virtuelle = racine de csv/
TRASH_DIR = ".trash"

_FORBIDDEN = re.compile(r'[\x00-\x1f/\\:*?"<>|]')
_MAX_NAME = 100
_MAX_LINES = 20000
_KEEP_BACKUPS = 20   # sauvegardes « avant-edition » conservées par fichier


class CsvManagerError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# --------------------------------------------------------------------------- #
# Validation des noms / chemins
# --------------------------------------------------------------------------- #
def clean_name(name, what="nom"):
    if not isinstance(name, str):
        raise CsvManagerError(f"Le {what} est invalide.")
    name = name.strip()
    if not name:
        raise CsvManagerError(f"Le {what} est vide.")
    if len(name) > _MAX_NAME:
        raise CsvManagerError(f"Le {what} est trop long (max {_MAX_NAME} caractères).")
    if _FORBIDDEN.search(name):
        raise CsvManagerError(
            f"Le {what} contient un caractère interdit (/ \\ : * ? \" < > | ou caractère de contrôle).")
    if name.startswith(".") or name.endswith("."):
        raise CsvManagerError(f"Le {what} ne peut ni commencer ni finir par un point.")
    return name


def _root(root=None):
    return root or CSV_ROOT


def _is_inside(root, path):
    root = os.path.realpath(root)
    path = os.path.realpath(path)
    return path == root or path.startswith(root + os.sep)


def _category_dir(category, root=None, must_exist=True):
    """Chemin du dossier d'une catégorie ('' ou « Général » -> racine)."""
    root = _root(root)
    if category in (None, "", ROOT_CATEGORY):
        return root
    name = clean_name(category, "nom de catégorie")
    path = os.path.join(root, name)
    if not _is_inside(root, path):
        raise CsvManagerError("Chemin de catégorie invalide.")
    if must_exist and not os.path.isdir(path):
        raise CsvManagerError(f"La catégorie « {name} » n'existe pas.", 404)
    return path


def _csv_path(category, name, root=None, must_exist=True):
    stem = clean_name(name[:-4] if isinstance(name, str) and name.lower().endswith(".csv") else name,
                      "nom de fichier")
    folder = _category_dir(category, root, must_exist=True)
    path = os.path.join(folder, stem + ".csv")
    if not _is_inside(_root(root), path):
        raise CsvManagerError("Chemin de fichier invalide.")
    if must_exist and not os.path.isfile(path):
        raise CsvManagerError(f"Le fichier « {stem}.csv » n'existe pas.", 404)
    return path


def split_key(key):
    """'Cat/fichier' -> ('Cat', 'fichier') ; 'fichier' -> ('', 'fichier')."""
    if not isinstance(key, str) or not key:
        raise CsvManagerError("Clé de fichier invalide.")
    if "/" in key:
        category, name = key.split("/", 1)
        return category, name
    return "", key


def resolve_key(key, root=None):
    """Chemin du CSV désigné par une clé du node (validé)."""
    category, name = split_key(key)
    return _csv_path(category, name, root, must_exist=True)


# --------------------------------------------------------------------------- #
# Lecture
# --------------------------------------------------------------------------- #
def read_lines(path):
    """Première colonne de chaque ligne non vide (comportement de FMJ-Speed-Prompt)."""
    lines = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.reader(f):
            if row and row[0].strip():
                lines.append(row[0].strip())
    return lines


def _make_key(category, stem):
    return stem if category == ROOT_CATEGORY else f"{category}/{stem}"


def _list_csv(folder):
    try:
        names = [e.name for e in os.scandir(folder)
                 if e.is_file() and e.name.lower().endswith(".csv") and not e.name.startswith(".")]
    except FileNotFoundError:
        return []
    return sorted(names, key=lambda n: n.lower())


def list_tree(root=None):
    root = _root(root)
    os.makedirs(root, exist_ok=True)

    folders = sorted(
        (e.name for e in os.scandir(root)
         if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")),
        key=str.lower)

    categories = []
    for category in [ROOT_CATEGORY] + folders:
        folder = root if category == ROOT_CATEGORY else os.path.join(root, category)
        files = []
        for filename in _list_csv(folder):
            stem = filename[:-4]
            try:
                lines = read_lines(os.path.join(folder, filename))
            except Exception as e:  # fichier illisible : on le signale sans casser le reste
                lines = [f"⚠️ Erreur: {e}"]
            files.append({"name": stem, "key": _make_key(category, stem), "lines": lines})
        categories.append({"name": category, "virtual": category == ROOT_CATEGORY, "files": files})
    return {"root_category": ROOT_CATEGORY, "categories": categories}


# --------------------------------------------------------------------------- #
# Écriture
# --------------------------------------------------------------------------- #
def _to_trash(path, root=None):
    root = _root(root)
    trash = os.path.join(root, TRASH_DIR)
    os.makedirs(trash, exist_ok=True)
    base = f"{time.strftime('%Y%m%d-%H%M%S')}__{os.path.basename(path)}"
    dest, n = os.path.join(trash, base), 1
    while os.path.exists(dest):
        dest = os.path.join(trash, f"{base}_{n}")
        n += 1
    shutil.move(path, dest)
    return dest


def _normalize_prompt(text):
    """Un prompt = un champ CSV. Les retours à la ligne internes sont conservés (normalisés en \n)."""
    return str(text).replace("\r\n", "\n").replace("\r", "\n").strip()


def _write_csv(path, prompts, mode="x"):
    # csv.writer met entre guillemets les champs contenant virgules, guillemets ou retours à la
    # ligne : un prompt multiligne reste UNE seule ligne CSV, et la lecture le restitue intact.
    with open(path, mode, encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        for prompt in prompts:
            writer.writerow([prompt])


def create_category(name, root=None):
    name = clean_name(name, "nom de catégorie")
    if name.lower() == ROOT_CATEGORY.lower():
        raise CsvManagerError(f"« {ROOT_CATEGORY} » est un nom réservé.")
    root = _root(root)
    os.makedirs(root, exist_ok=True)
    # insensible à la casse : évite « Paysages » + « paysages » (problèmes sous Windows/macOS)
    for e in os.scandir(root):
        if e.is_dir() and e.name.lower() == name.lower():
            raise CsvManagerError(f"La catégorie « {e.name} » existe déjà.", 409)
    path = os.path.join(root, name)
    if not _is_inside(root, path):
        raise CsvManagerError("Chemin de catégorie invalide.")
    os.mkdir(path)
    return {"category": name}


def delete_category(name, root=None):
    if name in (None, "", ROOT_CATEGORY):
        raise CsvManagerError(f"La catégorie « {ROOT_CATEGORY} » ne peut pas être supprimée.")
    path = _category_dir(name, root, must_exist=True)
    n_files = len(_list_csv(path))
    dest = _to_trash(path, root)
    return {"category": name, "files_moved_to_trash": n_files, "trash": os.path.basename(dest)}


def create_csv(category, name, lines=None, root=None):
    stem = clean_name(name[:-4] if isinstance(name, str) and name.lower().endswith(".csv") else name,
                      "nom de fichier")
    folder = _category_dir(category, root, must_exist=True)
    path = os.path.join(folder, stem + ".csv")
    if not _is_inside(_root(root), path):
        raise CsvManagerError("Chemin de fichier invalide.")
    for filename in _list_csv(folder):  # insensible à la casse
        if filename.lower() == (stem + ".csv").lower():
            raise CsvManagerError(f"Le fichier « {filename} » existe déjà.", 409)

    if lines is None:
        lines = []
    if not isinstance(lines, list):
        raise CsvManagerError("« lines » doit être une liste de textes.")
    clean_lines = [_normalize_prompt(l) for l in lines]
    clean_lines = [l for l in clean_lines if l]
    if len(clean_lines) > _MAX_LINES:
        raise CsvManagerError(f"Trop de lignes (max {_MAX_LINES}).")

    _write_csv(path, clean_lines, mode="x")
    return {"category": category or ROOT_CATEGORY, "file": stem, "lines": len(clean_lines),
            "key": _make_key(category or ROOT_CATEGORY, stem)}


def delete_csv(category, name, root=None):
    path = _csv_path(category, name, root, must_exist=True)
    dest = _to_trash(path, root)
    return {"category": category or ROOT_CATEGORY, "file": os.path.basename(path)[:-4],
            "trash": os.path.basename(dest)}


def merge_csv(category, name, root=None):
    """Fusionne toutes les lignes d'un CSV en UN seul prompt multiligne (réparation d'un prompt
    unique qui aurait été découpé). L'original est conservé dans csv/.trash/."""
    path = _csv_path(category, name, root, must_exist=True)
    prompts = read_lines(path)
    if len(prompts) < 2:
        raise CsvManagerError("Ce fichier contient déjà un seul prompt (ou est vide).")
    merged = "\n".join(prompts)

    root_dir = _root(root)
    trash = os.path.join(root_dir, TRASH_DIR)
    os.makedirs(trash, exist_ok=True)
    backup = os.path.join(trash, f"{time.strftime('%Y%m%d-%H%M%S')}__avant-fusion__{os.path.basename(path)}")
    n = 1
    while os.path.exists(backup):
        backup = f"{backup}_{n}"; n += 1
    shutil.copy2(path, backup)

    _write_csv(path, [merged], mode="w")
    return {"category": category or ROOT_CATEGORY, "file": os.path.basename(path)[:-4],
            "merged_lines": len(prompts), "backup": os.path.basename(backup)}


# --------------------------------------------------------------------------- #
# Édition du contenu d'un CSV
# --------------------------------------------------------------------------- #
def _version(raw_bytes):
    return hashlib.sha1(raw_bytes).hexdigest()


def read_csv_for_edit(category, name, root=None):
    """
    Contenu complet d'un CSV pour l'éditeur.
    Chaque élément = {"prompt": 1re colonne, "extra": colonnes suivantes}. Certains fichiers
    contiennent des virgules non protégées : le node n'utilise que la 1re colonne, mais les
    autres sont conservées à l'enregistrement pour ne rien perdre.
    « version » permet de détecter une modification du fichier entre la lecture et l'enregistrement.
    """
    path = _csv_path(category, name, root, must_exist=True)
    with open(path, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvManagerError("Fichier illisible : encodage UTF-8 attendu.")

    items = []
    for row in csv.reader(io.StringIO(text, newline="")):
        if not row:
            continue
        prompt = row[0].strip()
        extra = list(row[1:]) if any(c.strip() for c in row[1:]) else []
        if not prompt and not extra:
            continue
        items.append({"prompt": prompt, "extra": extra})
    return {"category": category or ROOT_CATEGORY, "file": os.path.basename(path)[:-4],
            "items": items, "version": _version(raw)}


def _prune_backups(root, basename):
    trash = os.path.join(_root(root), TRASH_DIR)
    suffix = f"__avant-edition__{basename}"
    backups = sorted((n for n in os.listdir(trash) if n.endswith(suffix)), reverse=True)
    for old in backups[_KEEP_BACKUPS:]:
        try:
            os.remove(os.path.join(trash, old))
        except OSError:
            pass


def save_csv(category, name, items, version=None, root=None):
    """
    Remplace le contenu d'un CSV (écriture atomique). L'ancienne version est copiée dans
    csv/.trash/ (« avant-edition »). Si « version » est fourni et ne correspond plus au fichier
    sur le disque, l'enregistrement est refusé (409) pour ne pas écraser une modification externe.
    """
    path = _csv_path(category, name, root, must_exist=True)
    if not isinstance(items, list):
        raise CsvManagerError("« items » doit être une liste.")
    if len(items) > _MAX_LINES:
        raise CsvManagerError(f"Trop de lignes (max {_MAX_LINES}).")

    rows = []
    for it in items:
        if isinstance(it, str):
            prompt, extra = it, []
        elif isinstance(it, dict):
            prompt, extra = it.get("prompt", ""), it.get("extra") or []
            if not isinstance(extra, list):
                raise CsvManagerError("Élément invalide : « extra » doit être une liste.")
        else:
            raise CsvManagerError("Élément invalide.")
        prompt = _normalize_prompt(prompt) if prompt is not None else ""
        extra = [str(c) for c in extra]
        if not any(c.strip() for c in extra):
            extra = []
        if not prompt and not extra:
            continue
        rows.append([prompt] + extra)

    with open(path, "rb") as f:
        current = f.read()
    if version is not None and version != _version(current):
        raise CsvManagerError(
            "Le fichier a été modifié depuis son ouverture (autre onglet ou édition manuelle). "
            "Fermez l'éditeur et rouvrez-le pour voir la dernière version.", 409)

    # sauvegarde de l'ancienne version
    trash = os.path.join(_root(root), TRASH_DIR)
    os.makedirs(trash, exist_ok=True)
    basename = os.path.basename(path)
    # horodatage + fraction de seconde : l'ordre alphabétique = l'ordre chronologique (purge fiable)
    stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1_000_000_000:09d}"
    backup = os.path.join(trash, f"{stamp}__avant-edition__{basename}")
    n = 1
    while os.path.exists(backup):
        backup = os.path.join(trash, f"{stamp}-{n}__avant-edition__{basename}")
        n += 1
    shutil.copy2(path, backup)

    # écriture atomique : fichier temporaire caché (non listé) puis remplacement
    tmp = os.path.join(os.path.dirname(path), f".{basename}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            for row in rows:
                writer.writerow(row)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    _prune_backups(root, basename)

    with open(path, "rb") as f:
        new_version = _version(f.read())
    return {"category": category or ROOT_CATEGORY, "file": basename[:-4], "prompts": len(rows),
            "version": new_version, "backup": os.path.basename(backup)}


# --------------------------------------------------------------------------- #
# Routes HTTP (enregistrées sur le serveur ComfyUI par __init__.py)
# --------------------------------------------------------------------------- #
def register_routes(routes):
    from aiohttp import web

    def _json_error(e):
        return web.json_response({"error": e.message}, status=e.status)

    async def _body(request):
        try:
            data = await request.json()
        except Exception:
            raise CsvManagerError("Corps de requête JSON invalide.")
        if not isinstance(data, dict):
            raise CsvManagerError("Corps de requête JSON invalide.")
        return data

    def _wrap(fn):
        async def handler(request):
            try:
                return web.json_response(await fn(request))
            except CsvManagerError as e:
                return _json_error(e)
            except FileExistsError:
                return web.json_response({"error": "L'élément existe déjà."}, status=409)
            except OSError as e:
                return web.json_response({"error": f"Erreur système : {e.strerror or e}"}, status=500)
        return handler

    async def tree(request):
        return list_tree()

    async def category_create(request):
        return create_category((await _body(request)).get("name"))

    async def category_delete(request):
        return delete_category((await _body(request)).get("name"))

    async def file_create(request):
        d = await _body(request)
        return create_csv(d.get("category"), d.get("name"), d.get("lines"))

    async def file_delete(request):
        d = await _body(request)
        return delete_csv(d.get("category"), d.get("name"))

    async def file_read(request):
        return read_csv_for_edit(request.query.get("category", ""), request.query.get("name", ""))

    async def file_save(request):
        d = await _body(request)
        return save_csv(d.get("category"), d.get("name"), d.get("items"), d.get("version"))

    async def file_merge(request):
        d = await _body(request)
        return merge_csv(d.get("category"), d.get("name"))

    # NOUVEAU : purge des compteurs increment/decrement (appelé par « 🔄 Reset All »)
    async def counters_reset(request):
        from . import fmj_counters
        data = await _body(request)
        fmj_counters.reset(data.get("counter_id"))
        return {"ok": True}

    routes.get("/fmj_sp/tree")(_wrap(tree))
    routes.get("/fmj_sp/file/read")(_wrap(file_read))
    routes.post("/fmj_sp/category/create")(_wrap(category_create))
    routes.post("/fmj_sp/category/delete")(_wrap(category_delete))
    routes.post("/fmj_sp/file/create")(_wrap(file_create))
    routes.post("/fmj_sp/file/delete")(_wrap(file_delete))
    routes.post("/fmj_sp/file/merge")(_wrap(file_merge))
    routes.post("/fmj_sp/file/save")(_wrap(file_save))
    routes.post("/fmj_sp/counters/reset")(_wrap(counters_reset))  # NOUVEAU

