"""Démarrage : python -m omniapi [--open]"""

import sys
from pathlib import Path

# Lancement discret (pythonw, démarrage avec Windows) : pas de console, on écrit dans un fichier.
if sys.stdout is None or sys.stderr is None:
    log_dir = Path(__file__).resolve().parents[1] / "data"
    log_dir.mkdir(exist_ok=True)
    _log = open(log_dir / "omniapi.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log

import threading  # noqa: E402
import time  # noqa: E402
import webbrowser  # noqa: E402

import uvicorn  # noqa: E402

from .main import PORT, app  # noqa: E402


def main():
    if "--open" in sys.argv:
        threading.Thread(target=lambda: (time.sleep(2), webbrowser.open(f"http://localhost:{PORT}")),
                         daemon=True).start()
    print(f"\n  OmniAPI tourne. Tableau de bord : http://localhost:{PORT}\n  Ferme cette fenêtre pour l'arrêter.\n")
    # 0.0.0.0 : le téléphone peut envoyer ses données sur le Wi-Fi de la maison.
    # Le tableau de bord, lui, reste réservé au PC (voir security.local_only).
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", PORT)) == 0:
            print(f"OmniAPI tourne déjà : ouverture de http://localhost:{PORT}")
            webbrowser.open(f"http://localhost:{PORT}")
            return
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
