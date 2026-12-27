# ComfyUI_FMJ_SP/llamacpp_launcher.py
"""
Démarrage automatique de llama-server pour le node FMJ-llama.cpp Chat.

SÉCURITÉ : la commande à exécuter n'est JAMAIS lue dans le workflow. Elle vient
uniquement du fichier local « llama_server.json » (voir llama_server.example.json),
que vous éditez vous-même : un workflow partagé ne peut pas faire exécuter une
commande de son choix. La commande est lancée sans shell, et seulement pour un
serveur local (127.0.0.1 / localhost).
"""

import atexit
import http.client
import json
import os
import shlex
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "llama_server.json")
EXAMPLE_FILE = os.path.join(BASE_DIR, "llama_server.example.json")
LOG_FILE = os.path.join(BASE_DIR, "llama_server.log")
DEFAULT_PROFILE = "(défaut)"
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "0.0.0.0", "::1"}

_owned = {}              # port -> (processus lancé par le node, nom du profil)
_lock = threading.Lock()


class LauncherError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# Détection de llama.cpp et création de la configuration
# --------------------------------------------------------------------------- #
# « llama-server » (binaire classique) ou « llama » (binaire unifié, sous-commande serve)
_BINARIES = ("llama-server", "llama")
_SEARCH_DIRS = (
    "~/.local/bin", "~/llama.cpp/build/bin", "~/llama.cpp/build/bin/Release",
    "/usr/local/bin", "/opt/homebrew/bin",
    "%LOCALAPPDATA%/Microsoft/WinGet/Links",
)


def find_llama():
    """Chemin absolu de llama.cpp sur cette machine, ou None."""
    for name in _BINARIES:
        found = shutil.which(name)
        if found:
            return os.path.abspath(found)
    exe = ".exe" if os.name == "nt" else ""
    for folder in _SEARCH_DIRS:
        folder = os.path.expanduser(os.path.expandvars(folder))
        for name in _BINARIES:
            path = os.path.join(folder, name + exe)
            if os.path.isabs(path) and os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def create_config():
    """
    Écrit llama_server.json s'il n'existe pas et que llama.cpp est trouvé.
    N'écrase jamais un fichier existant. auto_start reste à false : c'est
    l'utilisateur qui active le démarrage automatique.
    """
    if os.path.exists(CONFIG_FILE):
        return False
    binary = find_llama()
    if not binary:
        return False
    command = [binary]
    if os.path.splitext(os.path.basename(binary))[0].lower() == "llama":
        command.append("serve")
    command += ["-ngl", "99", "-c", "16384"]
    data = {"auto_start": False, "default": "routeur", "profiles": {"routeur": command}}
    try:
        with open(CONFIG_FILE, "x", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except OSError as e:
        print(f"[llama.cpp Chat] impossible d'écrire {CONFIG_FILE} : {e}")
        return False
    print(f"[llama.cpp Chat] llama.cpp détecté ({binary}) : {CONFIG_FILE} créé.")
    return True


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
def load_config():
    create_config()
    if not os.path.isfile(CONFIG_FILE):
        raise LauncherError(
            "Démarrage automatique : llama.cpp introuvable. Installez-le, ou copiez "
            f"« {EXAMPLE_FILE} » en « {CONFIG_FILE} », puis adaptez la commande.")
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        profiles = data["profiles"]
        if not isinstance(profiles, dict) or not profiles:
            raise ValueError("« profiles » est vide")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise LauncherError(f"Fichier {CONFIG_FILE} invalide : {e}")
    default = data.get("default") or next(iter(profiles))
    return default, profiles


def forced_auto_start():
    """Vrai si llama_server.json contient "auto_start": true (démarrage quel que soit l'interrupteur du node)."""
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
            return json.load(f).get("auto_start") is True
    except (OSError, ValueError, AttributeError):
        return False


def default_model():
    """Valeur "model" de llama_server.json : modèle utilisé quand le node est sur « auto » (mode routeur)."""
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
            name = json.load(f).get("model")
        return name if isinstance(name, str) and name else None
    except (OSError, ValueError, AttributeError):
        return None


def profile_names():
    """Liste pour le menu déroulant (lue au chargement, touche R pour rafraîchir)."""
    try:
        return [DEFAULT_PROFILE] + list(load_config()[1])
    except LauncherError:
        return [DEFAULT_PROFILE]


def _resolve_profile(name):
    default, profiles = load_config()
    name = default if name in (None, "", DEFAULT_PROFILE) else name
    if name not in profiles:
        raise LauncherError(f"Profil « {name} » absent de {CONFIG_FILE} "
                            f"(profils disponibles : {', '.join(profiles)}).")
    return name, profiles[name]


def build_command(command, port):
    """Liste d'arguments à partir de la configuration, avec --host/--port cohérents avec server_url."""
    if isinstance(command, str):
        args = shlex.split(command, posix=os.name != "nt")
        if os.name == "nt":
            args = [a.strip('"') for a in args]
    elif isinstance(command, list):
        args = [str(a) for a in command]
    else:
        raise LauncherError("La commande d'un profil doit être une liste ou un texte.")
    if not args:
        raise LauncherError("La commande du profil est vide.")
    args = [os.path.expanduser(os.path.expandvars(a)) for a in args]

    if "--port" in args:
        i = args.index("--port")
        if i + 1 >= len(args) or args[i + 1] != str(port):
            raise LauncherError(f"Le --port du profil ne correspond pas à server_url (port {port}). "
                                "Retirez --port du profil : le node l'ajoute lui-même.")
    else:
        args += ["--port", str(port)]
    if "--host" not in args:
        args += ["--host", "127.0.0.1"]
    return args


# --------------------------------------------------------------------------- #
# État et arrêt du serveur
# --------------------------------------------------------------------------- #
def server_state(server, timeout=3):
    """'ready', 'loading' (modèle en cours de chargement ou serveur occupé) ou 'down'."""
    try:
        with urllib.request.urlopen(server.rstrip("/") + "/health", timeout=timeout):
            return "ready"
    except urllib.error.HTTPError as e:
        return "loading" if e.code == 503 else "ready"   # il répond : il est lancé
    except urllib.error.URLError as e:
        return "loading" if isinstance(e.reason, (socket.timeout, TimeoutError)) else "down"
    except (socket.timeout, TimeoutError):
        return "loading"
    except (OSError, http.client.HTTPException, ValueError):
        return "down"


def _port_of(server):
    u = urllib.parse.urlparse(server)
    return u.hostname, u.port or (443 if u.scheme == "https" else 80)


def owns_server(server):
    """Vrai si le serveur de cette adresse a été lancé par le node et tourne encore."""
    entry = _owned.get(_port_of(server)[1])
    return bool(entry) and entry[0].poll() is None


def _terminate(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


def stop_server(server):
    """Arrête le serveur s'il a été lancé par le node (jamais un serveur lancé à la main)."""
    with _lock:
        entry = _owned.pop(_port_of(server)[1], None)
        if not entry:
            return False
        _terminate(entry[0])
        return True


@atexit.register
def _stop_all():
    for proc, _ in list(_owned.values()):
        try:
            _terminate(proc)
        except Exception:
            pass


def _log_tail(lines=15):
    try:
        with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-lines:]).strip() or "(journal vide)"
    except OSError:
        return "(journal illisible)"


# --------------------------------------------------------------------------- #
# Démarrage
# --------------------------------------------------------------------------- #
def _wait_ready(server, proc, timeout, poll_interval):
    deadline = time.monotonic() + timeout
    while True:
        if proc is not None and proc.poll() is not None:
            raise LauncherError(
                f"llama-server s'est arrêté au démarrage (code {proc.returncode}). "
                f"Fin du journal {LOG_FILE} :\n{_log_tail()}")
        if server_state(server) == "ready":
            return
        if time.monotonic() > deadline:
            if proc is not None:
                _terminate(proc)
            raise LauncherError(
                f"llama-server n'est pas prêt après {timeout} s. Au premier lancement, le téléchargement "
                f"du modèle peut être long : augmentez start_timeout. Fin du journal {LOG_FILE} :\n{_log_tail()}")
        time.sleep(poll_interval)


def ensure_server(server, profile=DEFAULT_PROFILE, timeout=600, poll_interval=1.0):
    """
    Lance llama-server si rien ne répond à l'adresse donnée, et attend qu'il soit prêt.
    Retourne un texte d'information ("" s'il n'y avait rien à faire).
    """
    host, port = _port_of(server)
    with _lock:
        entry = _owned.get(port)
        if entry and entry[0].poll() is not None:     # il a planté ou a été fermé
            _owned.pop(port)
            entry = None

        note = ""
        state = server_state(server)

        if entry:
            wanted, _ = _resolve_profile(profile)
            if wanted != entry[1]:                    # changement de profil : on relance
                _terminate(entry[0])
                _owned.pop(port)
                note = f"🔁 Profil changé ({entry[1]} → {wanted}) : serveur relancé. "
                entry, state = None, "down"
            elif state != "ready":                    # encore en train de démarrer
                _wait_ready(server, entry[0], timeout, poll_interval)
                return ""
            else:
                return ""
        elif state != "down":                         # lancé en dehors du node : on n'y touche pas
            if state == "loading":
                _wait_ready(server, None, timeout, poll_interval)
            if profile not in (None, "", DEFAULT_PROFILE):
                return "ℹ️ Un serveur est déjà lancé (hors du node) : server_profile est ignoré."
            return ""

        if host not in _LOCAL_HOSTS:
            raise LauncherError(f"Démarrage automatique réservé à un serveur local (server_url pointe vers {host}).")

        name, command = _resolve_profile(profile)
        args = build_command(command, port)
        started = time.monotonic()
        try:
            with open(LOG_FILE, "w", encoding="utf-8") as log:
                proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log,
                                        stderr=subprocess.STDOUT)
        except FileNotFoundError:
            raise LauncherError(f"Programme introuvable : « {args[0]} ». Indiquez son chemin complet "
                                f"dans {CONFIG_FILE}.")
        except OSError as e:
            raise LauncherError(f"Impossible de lancer « {args[0]} » : {e}")
        _owned[port] = (proc, name)
        print(f"[llama.cpp Chat] démarrage de llama-server (profil {name}) : {' '.join(args)}")
        try:
            _wait_ready(server, proc, timeout, poll_interval)
        except BaseException:
            _terminate(proc)
            _owned.pop(port, None)
            raise
        return note + f"🚀 llama-server démarré (profil « {name} ») en {time.monotonic() - started:.0f} s."
