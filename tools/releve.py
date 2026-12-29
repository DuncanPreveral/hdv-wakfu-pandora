"""Transforme une vidéo de l'HDV en relevé daté (data/releves/<date>_<recherche>.json).

Usage :
  python tools/releve.py videos/xxx.mp4 --date 2026-12-28 --recherche equipements-legendaire-156-170
  python tools/releve.py videos/xxx.mp4 --date 2026-12-21 --recherche ... --sortie essai.json

Étapes : détection des pages stables, OCR (Tesseract, fra), correction des noms par
la liste officielle du CDN (data/items_cdn/), contrôles, puis écriture du JSON.
Si un contrôle échoue, rien n'est écrit et les lignes en cause sont affichées.

Les filtres (type, rareté, niveaux, tri) sont repris du dernier relevé de la même
recherche ; pour une nouvelle recherche, les donner avec --type, --rarete, etc.

Prérequis : pip install opencv-python pytesseract, Tesseract installé avec la langue
fra. Le dossier des langues se règle avec TESSDATA_PREFIX (par défaut ~/tessdata
s'il existe), l'exécutable avec TESSERACT_CMD.
"""
import argparse
import difflib
import json
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path

import cv2
import numpy as np
import pytesseract

import icones

RACINE = Path(__file__).resolve().parent.parent
RELEVES = RACINE / "data" / "releves"
CACHE_CDN = RACINE / "data" / "items_cdn"

RARETES = {"Commun": 0, "Inhabituel": 1, "Rare": 2, "Mythique": 3,
           "Légendaire": 4, "Relique": 5, "Souvenir": 6, "Épique": 7}
SEUIL_NOM = 0.85          # en dessous, la correspondance avec le CDN est jugée faible
IMAGES_PAR_PAGE = 9       # images comparées par page, pour repérer une infobulle de passage


# ---------------------------------------------------------------- OCR

def regler_tesseract():
    cmd = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not cmd:
        defaut = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        cmd = str(defaut) if defaut.exists() else None
    if not cmd:
        sys.exit("Tesseract introuvable : l'installer ou donner son chemin dans TESSERACT_CMD.")
    pytesseract.pytesseract.tesseract_cmd = cmd
    if "TESSDATA_PREFIX" not in os.environ and (Path.home() / "tessdata").is_dir():
        os.environ["TESSDATA_PREFIX"] = str(Path.home() / "tessdata")
    if "fra" not in pytesseract.get_languages():
        sys.exit("La langue « fra » de Tesseract est absente (fra.traineddata, voir TESSDATA_PREFIX).")


def preparer(img, echelle=3):
    """Texte clair sur fond sombre -> texte noir sur fond blanc, agrandi."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, None, fx=echelle, fy=echelle, interpolation=cv2.INTER_CUBIC)
    _, b = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    return cv2.copyMakeBorder(b, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)


def lire_entier(img):
    t = pytesseract.image_to_string(preparer(img), lang="eng",
                                    config="--psm 7 -c tessedit_char_whitelist=0123456789")
    t = re.sub(r"\D", "", t)
    return int(t) if t else None


def lire_texte(img, psm=6):
    t = pytesseract.image_to_string(preparer(img), lang="fra", config=f"--psm {psm}")
    return " ".join(t.split())


# ---------------------------------------------------------------- vidéo

def zone(f, z):
    return f[z["y0"]:z["y1"], z["x0"]:z["x1"]]


def ouvrir(video):
    """cv2.VideoCapture ne sait pas ouvrir un chemin accentué sous Windows : on passe
    alors par le chemin court 8.3, ou à défaut par une copie temporaire."""
    video = Path(video)
    cap = cv2.VideoCapture(str(video))
    if cap.isOpened() or not video.exists():
        return cap
    if os.name == "nt":
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(str(video.resolve()), buf, 1024):
            cap = cv2.VideoCapture(buf.value)
    return cap


def mesurer_decalage(f, cfg):
    """Décalage (dx, dy) de la fenêtre HDV par rapport aux coordonnées de config.json,
    trouvé en cherchant l'en-tête des colonnes dans l'image."""
    g = cfg.get("gabarit_entete")
    if not g:
        return 0, 0
    gab = cv2.imread(str(RACINE / g["fichier"]))
    res = cv2.matchTemplate(f, gab, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(res)
    if score < g["score_min"]:
        sys.exit(f"En-tête des colonnes introuvable dans la vidéo (score {score:.2f}) : "
                 "la capture doit montrer la fenêtre de l'HDV entière.")
    return x - g["x0"], y - g["y0"]


def recaler(f, dx, dy, larg, haut):
    """Ramène l'image dans le repère de config.json (fond noir là où il manque des pixels)."""
    if (dx, dy) == (0, 0) and f.shape[1] == larg and f.shape[0] == haut:
        return f
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    return cv2.warpAffine(f, m, (larg, haut), borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def effacer_passages(lot, cfg):
    """Image du milieu du lot, où chaque ligne masquée un instant (infobulle, curseur) est
    remplacée par la médiane du lot. Les autres lignes ne changent pas du tout : l'OCR est
    sensible au moindre pixel."""
    f, med = lot[len(lot) // 2].copy(), np.sort(np.stack(lot), axis=0)[len(lot) // 2]
    ecart = cv2.cvtColor(cv2.absdiff(f, med), cv2.COLOR_BGR2GRAY)
    li, zl = cfg["lignes"], cfg["zone_lignes"]
    zones = [cfg["page"], cfg["total_objets"]]
    for k in range(li["par_page"]):
        y = li["centre_ligne_1"] + li["pas"] * k
        zones.append({"y0": y - 27, "y1": y + 27, "x0": zl["x0"], "x1": zl["x1"]})
    for z in zones:
        if (zone(ecart, z) > 40).sum() >= 20:      # 0 pixel sans passage, 247 avec une infobulle
            zone(f, z)[:] = zone(med, z)
    return f


def pages_stables(video, cfg):
    """Renvoie l'image du milieu de chaque segment stable (une par page affichée),
    débarrassée de ce qui n'a fait que passer devant."""
    det, zl = cfg["detection"], cfg["zone_lignes"]
    cap = ouvrir(video)
    if not cap.isOpened():
        sys.exit(f"Impossible d'ouvrir {video}")
    larg, haut = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    attendu = cfg["capture"]
    L, H = attendu["largeur"], attendu["hauteur"]
    ok, f0 = cap.read()
    if not ok:
        sys.exit(f"Vidéo vide : {video}")
    dx, dy = mesurer_decalage(f0, cfg)
    # Toutes les zones lues doivent tomber dans la vidéo une fois le décalage appliqué.
    zones = [cfg["zone_lignes"], cfg["page"], cfg["total_objets"]]
    if (min(z["x0"] for z in zones) + dx < 0 or max(z["x1"] for z in zones) + dx > larg
            or min(z["y0"] for z in zones) + dy < 0 or max(z["y1"] for z in zones) + dy > haut):
        sys.exit(f"Vidéo en {larg}×{haut}, fenêtre décalée de ({dx:+d}, {dy:+d}) px : une partie de "
                 "l'HDV est hors de l'image. Recadrer la vidéo sur la fenêtre entière.")
    if (larg, haut, dx, dy) != (L, H, 0, 0):
        print(f"Attention : vidéo en {larg}×{haut} au lieu de {L}×{H}, "
              f"fenêtre décalée de ({dx:+d}, {dy:+d}) px : images recalées.")
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    # 1er passage : écart d'une image à la suivante, sans garder les images en mémoire.
    ecarts, prec, n = [], None, 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        f = recaler(f, dx, dy, L, H)
        g = cv2.cvtColor(zone(f, zl), cv2.COLOR_BGR2GRAY)
        if prec is not None:
            ecarts.append(cv2.absdiff(g, prec).mean())
        prec, n = g, n + 1
    cap.release()

    segs, debut = [], 0
    for k, e in enumerate(ecarts, start=1):
        if e > det["seuil_difference"]:
            segs.append((debut, k - 1))
            debut = k
    segs.append((debut, n - 1))
    segs = [(a, b) for a, b in segs if b - a + 1 >= det["images_stables_min"]]

    # 2e passage : images réparties dans chaque segment (nombre impair, donc avec celle du milieu).
    cap, images, k = ouvrir(video), [], 0
    for a, b in segs:
        nb = min(IMAGES_PAR_PAGE, b - a + 1)
        nb -= 1 - nb % 2
        cible, lot = {a + (b - a) * (2 * i + 1) // (2 * nb) for i in range(nb)}, []
        while k <= b:
            ok, f = cap.read()
            if not ok:
                break
            if k in cible:
                lot.append(recaler(f, dx, dy, L, H))
            k += 1
        if lot:
            images.append(((a + b) // 2, effacer_passages(lot, cfg)))
    cap.release()

    # La même page vue deux fois de suite (souris qui bouge) n'est gardée qu'une fois.
    pages, prec = [], None
    for k, f in images:
        g = cv2.cvtColor(zone(f, zl), cv2.COLOR_BGR2GRAY)
        if prec is not None and cv2.absdiff(g, prec).mean() < det["seuil_difference"]:
            continue
        prec = g
        pages.append((k, f))
    return pages


def lire_page(f, cfg):
    li, col = cfg["lignes"], cfg["colonnes"]
    t = lire_texte(zone(f, cfg["page"]), psm=7)
    m = re.search(r"(\d+)\s*/+\s*(\d+)", t)   # la barre est parfois lue « // »
    num, nb = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    t = lire_texte(zone(f, cfg["total_objets"]), psm=7)
    m = re.search(r"\d[\d ]*", t)
    total = int(m.group(0).replace(" ", "")) if m else None

    lignes = []
    for k in range(li["par_page"]):
        y = li["centre_ligne_1"] + li["pas"] * k
        ic = col["icone"]
        icone = f[y - ic["demi_hauteur"]:y + ic["demi_hauteur"], ic["x0"]:ic["x1"]]
        if icone.std() <= 15:      # ligne vide : fond uni, sans icône
            continue
        h = slice(y - 27, y + 27)  # les noms longs tiennent sur deux lignes
        lignes.append({"ligne": k + 1, "icone": icone,
                       "nom_lu": lire_texte(f[h, col["nom"]["x0"]:col["nom"]["x1"]]),
                       "niveau": lire_entier(f[h, col["niveau"]["x0"]:col["niveau"]["x1"]]),
                       "quantite": lire_entier(f[h, col["quantite"]["x0"]:col["quantite"]["x1"]]),
                       "prix": lire_entier(f[h, col["prix"]["x0"]:col["prix"]["x1"]])})
    return num, nb, total, lignes


# ---------------------------------------------------------------- noms

def normaliser(s):
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def noms_cdn(rarete):
    versions = sorted(p for p in CACHE_CDN.iterdir() if p.is_dir()) if CACHE_CDN.exists() else []
    if not versions:
        sys.exit("Aucun cache CDN dans data/items_cdn/ : lancer d'abord python tools/maj_cdn.py.")
    items = json.loads((versions[-1] / "items.json").read_text(encoding="utf-8"))
    r = RARETES.get(rarete)
    par_niveau = {}
    for it in items:
        d = it["definition"]["item"]
        nom = (it.get("title") or {}).get("fr")
        if nom and (r is None or d["baseParameters"]["rarity"] == r):
            par_niveau.setdefault(d["level"], set()).add(nom)
    return {niv: {normaliser(n): n for n in noms} for niv, noms in par_niveau.items()}


def corriger(nom_lu, niveau, index):
    """Nom officiel le plus proche au même niveau et à la même rareté, et son score."""
    cands = index.get(niveau, {})
    cle = normaliser(nom_lu)
    if cle in cands:
        return cands[cle], 1.0
    meilleur, score = None, 0.0
    for c, nom in cands.items():
        s = difflib.SequenceMatcher(None, cle, c).ratio()
        # un nom coupé à droite par la colonne (« Rictus l'expressi ») est un préfixe
        if len(cle) >= 12 and c.startswith(cle):
            s = max(s, 0.95)
        if s > score:
            meilleur, score = nom, s
    return meilleur, score


# ---------------------------------------------------------------- filtres affichés

def controler_filtres(f, cfg, recherche):
    """Problèmes entre les filtres visibles dans l'image et ceux de la recherche."""
    fa = cfg["filtres_affiches"]
    lettres = lambda t: re.sub(r"[^a-z0-9]", "", normaliser(t))      # l'OCR perd des espaces
    pastilles, champ = lire_texte(zone(f, fa["pastilles"]), psm=7), lire_texte(zone(f, fa["champ"]), psm=7)
    attendu, erreurs = fa["attendu"].get(recherche), []
    if attendu is None:
        print(f"Attention : filtres non contrôlés, « {recherche} » est absente de config.json "
              f"(filtres_affiches). Pastilles lues : « {pastilles} »")
    elif lettres(pastilles) != lettres(attendu):
        erreurs.append(f"filtres affichés « {pastilles} », attendus « {attendu} »")
    if lettres(champ) != "rechercher":
        erreurs.append(f"le champ de recherche n'est pas vide : « {champ} »")
    if zone(f, fa["case_achetable"]).mean() > 100:      # 12 décochée, 219 cochée
        erreurs.append("la case « Je peux l'acheter » est cochée")
    return erreurs


# ---------------------------------------------------------------- relevé

def filtres(args):
    if args.type:
        manque = [o for o in ("rarete", "niveau_min", "niveau_max", "tri") if getattr(args, o) is None]
        if manque:
            sys.exit("Filtres incomplets, il manque : " + ", ".join("--" + m.replace("_", "-") for m in manque))
        return {"type": args.type, "rarete": args.rarete, "niveau_min": args.niveau_min,
                "niveau_max": args.niveau_max, "tri": args.tri}
    prec = sorted(RELEVES.glob(f"*_{args.recherche}.json"))
    if not prec:
        sys.exit(f"Première vidéo de la recherche « {args.recherche} » : donner --type, --rarete, "
                 "--niveau-min, --niveau-max et --tri.")
    return json.loads(prec[-1].read_text(encoding="utf-8"))["filtres"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--date", required=True, help="AAAA-MM-JJ")
    ap.add_argument("--recherche", required=True, help="ex. equipements-legendaire-156-170")
    ap.add_argument("--sortie", help="fichier à écrire (par défaut data/releves/<date>_<recherche>.json)")
    ap.add_argument("--type")
    ap.add_argument("--rarete", choices=list(RARETES))
    ap.add_argument("--niveau-min", type=int)
    ap.add_argument("--niveau-max", type=int)
    ap.add_argument("--tri")
    args = ap.parse_args()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
        sys.exit("--date doit être au format AAAA-MM-JJ.")
    if not re.fullmatch(r"[a-z0-9-]+", args.recherche):
        sys.exit("--recherche : minuscules, chiffres et tirets seulement.")

    sortie = Path(args.sortie) if args.sortie else RELEVES / f"{args.date}_{args.recherche}.json"
    if sortie.exists():
        sys.exit(f"{sortie} existe déjà : un relevé validé ne se modifie pas (voir CLAUDE.md).")

    cfg = json.loads((RACINE / "config.json").read_text(encoding="utf-8"))
    filt = filtres(args)
    regler_tesseract()
    index = noms_cdn(filt["rarete"])

    pages = pages_stables(args.video, cfg)
    print(f"{len(pages)} pages stables détectées. Lecture…")

    offres, numeros, nbs, totaux = [], [], set(), set()
    erreurs = controler_filtres(pages[0][1], cfg, args.recherche) if pages else ["aucune page stable détectée"]
    if erreurs:      # mauvaise recherche : inutile de lire les pages
        sys.exit("Aucun relevé écrit :\n" + "\n".join("  - " + e for e in erreurs))
    for rang, (img, f) in enumerate(pages, start=1):
        num, nb, total, lignes = lire_page(f, cfg)
        ou = f"page {num if num else '?'} (image {img})"
        if num is None:
            erreurs.append(f"{ou} : numéro « Page X / N » illisible")
        numeros.append(num)
        nbs.add(nb)
        totaux.add(total)
        for l in lignes:
            nom, score = corriger(l["nom_lu"], l["niveau"], index)
            o = {"page": num, "nom": nom if score >= SEUIL_NOM else None,
                 "niveau": l["niveau"], "quantite": l["quantite"], "prix": l["prix"]}
            lieu = f"{ou}, ligne {l['ligne']}"
            if o["nom"] is None:
                erreurs.append(f"{lieu} : nom « {l['nom_lu']} » sans correspondance sûre "
                               f"(meilleure : {nom!r}, score {score:.2f})")
            elif score < 1.0:
                print(f"  corrigé  {lieu} : « {l['nom_lu']} » -> « {nom} » ({score:.2f})")
            for c in ("niveau", "quantite", "prix"):
                if not isinstance(o[c], int) or o[c] <= 0:
                    erreurs.append(f"{lieu} : {c} illisible ou nul ({o[c]!r})")
            if isinstance(o["niveau"], int) and not filt["niveau_min"] <= o["niveau"] <= filt["niveau_max"]:
                erreurs.append(f"{lieu} : niveau {o['niveau']} hors du filtre "
                               f"{filt['niveau_min']}–{filt['niveau_max']}")
            o["_lieu"], o["_icone"] = lieu, l["icone"]
            offres.append(o)

    # Contrôles obligatoires (CLAUDE.md, pipeline étape 4).
    if len(nbs) != 1 or None in nbs:
        erreurs.append(f"nombre de pages « / N » incohérent ou illisible : {sorted(nbs, key=str)}")
    if len(totaux) != 1 or None in totaux:
        erreurs.append(f"total « N Objets » incohérent ou illisible : {sorted(totaux, key=str)}")
    nb = next(iter(nbs)) if len(nbs) == 1 else None
    total = next(iter(totaux)) if len(totaux) == 1 else None
    if nb and numeros != list(range(1, nb + 1)):
        manquantes = sorted(set(range(1, nb + 1)) - set(n for n in numeros if n))
        doublons = sorted({n for n in numeros if n and numeros.count(n) > 1})
        erreurs.append(f"pages lues {numeros} : attendues 1 à {nb}"
                       f" (manquantes : {manquantes or 'aucune'}, doublons : {doublons or 'aucun'})")
    if total is not None and len(offres) != total:
        erreurs.append(f"{len(offres)} lignes lues pour {total} objets affichés")

    prix = [o["prix"] for o in offres if isinstance(o["prix"], int)]
    sens = None
    if len(prix) >= 2 and prix[0] != prix[-1]:
        sens = "décroissant" if prix[0] > prix[-1] else "croissant"
        for a, b in zip(offres, offres[1:]):
            if isinstance(a["prix"], int) and isinstance(b["prix"], int):
                if (sens == "décroissant" and b["prix"] > a["prix"]) or (sens == "croissant" and b["prix"] < a["prix"]):
                    erreurs.append(f"ordre {sens} rompu : {a['prix']} ({a['_lieu']}) puis {b['prix']} ({b['_lieu']})")

    if erreurs:
        print(f"\n{len(erreurs)} problème(s), aucun relevé écrit :")
        for e in erreurs:
            print("  -", e)
        sys.exit(1)

    nouvelles = 0
    for o in offres:
        nouvelles += icones.enregistrer(o["nom"], o.pop("_icone"))
        del o["_lieu"]
    releve = {"date": args.date, "recherche": args.recherche, "filtres": filt,
              "total_affiche": total, "pages": nb, "offres": offres}
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps(releve, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nContrôles réussis : {len(offres)} offres, {nb} pages, prix en ordre {sens}.")
    print(f"Écrit : {sortie}")
    if nouvelles:
        print(f"{nouvelles} nouvelle(s) icône(s) dans {icones.DOSSIER.relative_to(RACINE)}.")


if __name__ == "__main__":
    main()
