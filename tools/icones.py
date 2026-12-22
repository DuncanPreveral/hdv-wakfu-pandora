"""Icônes des objets, découpées dans les vidéos : une image PNG par objet dans data/icones/.

releve.py y ajoute l'icône de chaque objet jamais vu ; build_site.py en fait la planche
docs/icons.jpg. Une icône déjà présente n'est jamais remplacée.
"""
import re
import unicodedata
from pathlib import Path

import cv2

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = RACINE / "data" / "icones"
TAILLE = 48          # côté d'une case de la planche, en px
COLONNES = 15        # cases par ligne de la planche
QUALITE_JPEG = 90


def fichier(nom):
    """« L'Égérie » -> data/icones/l-egerie.png"""
    s = unicodedata.normalize("NFKD", nom.replace("Œ", "Oe").replace("œ", "oe").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return DOSSIER / (re.sub(r"[^a-z0-9]+", "-", s).strip("-") + ".png")


def enregistrer(nom, img):
    """Écrit l'icône de l'objet si elle n'existe pas encore. Renvoie True si écrite."""
    p = fichier(nom)
    if p.exists():
        return False
    DOSSIER.mkdir(parents=True, exist_ok=True)
    img = cv2.resize(img, (TAILLE, TAILLE), interpolation=cv2.INTER_AREA)
    if not cv2.imwrite(str(p), img):
        raise OSError(f"Impossible d'écrire {p}")
    return True
