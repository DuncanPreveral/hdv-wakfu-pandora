"""Vidéo → relevé → site → GitHub, sans intervention.

Usage : python tools/publier.py videos/2026-12-28_equipements-legendaire-156-170.mp4

Lancé par tools/enregistrer.py à la fin de chaque vidéo ; s'utilise aussi à la main.
La date et la recherche viennent du nom du fichier. Au premier problème, il s'arrête :
un relevé refusé par les contrôles de releve.py n'est ni écrit, ni commité, ni publié.
Seuls le relevé, les icônes et les fichiers générés du site sont commités.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BRANCHE = "main"           # celle que sert GitHub Pages


def lancer(*cmd, delai=900):
    """Lance une commande sans fenêtre et renvoie sa sortie ; arrête tout si elle échoue."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "GIT_TERMINAL_PROMPT": "0", "OMP_THREAD_LIMIT": "1"}
    try:
        r = subprocess.run(cmd, cwd=RACINE, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=delai,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        sys.exit(f"« {' '.join(map(str, cmd[:3]))} » n'a pas répondu en {delai} s.")
    if r.returncode:
        lignes = [l for l in r.stdout.strip().splitlines() if not l.startswith("  corrigé")]
        sys.exit("\n".join(lignes[-15:]))
    return r.stdout.strip()


def main():
    for flux in (sys.stdout, sys.stderr):
        flux.reconfigure(encoding="utf-8", line_buffering=True)
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    video = Path(sys.argv[1])
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d)(?:_\d\dh\d{4})?_([a-z0-9-]+)", video.stem)
    if not m:
        sys.exit(f"Nom de vidéo inattendu : {video.name} (AAAA-MM-JJ_recherche.mp4).")
    date, recherche = m.groups()
    cfg = json.loads((RACINE / "config.json").read_text(encoding="utf-8"))
    if recherche not in cfg["filtres_affiches"]["attendu"]:
        sys.exit(f"« {recherche} » est absente de config.json (filtres_affiches) : "
                 "sans contrôle des filtres, pas de publication automatique.")
    branche = lancer("git", "branch", "--show-current")
    if branche != BRANCHE:
        sys.exit(f"Le dépôt est sur la branche « {branche} » et non « {BRANCHE} » : rien n'est fait.")

    sortie = lancer(sys.executable, "tools/releve.py", str(video.resolve()), "--date", date,
                    "--recherche", recherche)
    print(next(l for l in sortie.splitlines() if l.startswith("Contrôles réussis")))
    print(lancer(sys.executable, "tools/build_site.py").splitlines()[-1])

    chemins = [f"data/releves/{date}_{recherche}.json", "data/icones", "docs/data.json", "docs/icons.jpg"]
    lancer("git", "add", "--", *chemins)
    lancer("git", "commit", "-m", f"Relevé du {date[8:]}/{date[5:7]}", "--", *chemins)
    print("Commité.")
    lancer("git", "push", "origin", BRANCHE, delai=120)
    print(f"Relevé du {date[8:]}/{date[5:7]} publié : le site se met à jour d'ici une à deux minutes.")


if __name__ == "__main__":
    main()
