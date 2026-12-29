"""Met à jour le cache local des JSON officiels Ankama (data/items_cdn/<version>/).

Ankama demande de télécharger ces fichiers une fois et de les garder en cache.
Ce script ne télécharge donc que si la version publiée n'est pas déjà en cache :
- version déjà présente : 1 seule requête (config.json), rien d'autre ;
- nouvelle version : 1 requête par fichier, une fois pour toutes.
À lancer à la main, de temps en temps (après une mise à jour du jeu par exemple).

Usage : python tools/maj_cdn.py
"""
import json
import sys
import urllib.request
from pathlib import Path

BASE = "https://wakfu.cdn.ankama.com/gamedata"
TYPES = ["items", "actions", "equipmentItemTypes", "itemProperties", "states",
         "jobsItems", "recipes", "recipeIngredients", "recipeResults", "recipeCategories"]
CACHE = Path(__file__).resolve().parent.parent / "data" / "items_cdn"


def telecharger(url):
    req = urllib.request.Request(url, headers={"User-Agent": "suivi-hdv (script personnel)"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def main():
    version = json.loads(telecharger(f"{BASE}/config.json"))["version"]
    dossier = CACHE / version
    if all((dossier / f"{t}.json").exists() for t in TYPES):
        print(f"Version {version} déjà en cache : rien à télécharger.")
        return
    dossier.mkdir(parents=True, exist_ok=True)
    for t in TYPES:
        cible = dossier / f"{t}.json"
        if cible.exists():
            continue
        contenu = telecharger(f"{BASE}/{version}/{t}.json")
        json.loads(contenu)  # refuse un fichier tronqué ou invalide
        tmp = cible.with_suffix(".part")
        tmp.write_bytes(contenu)
        tmp.replace(cible)
        print(f"  {t}.json : {len(contenu) // 1024} Ko")
    print(f"Version {version} en cache dans {dossier}.")


if __name__ == "__main__":
    try:
        main()
    except OSError as e:
        sys.exit(f"Échec du téléchargement : {e}")
