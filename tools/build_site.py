"""Régénère docs/data.json et docs/icons.jpg à partir de tous les relevés de data/releves/
et des icônes de data/icones/ (écrites par releve.py).

Les fiches des objets (ID officiel, type, icône, caractéristiques) viennent des
fichiers du CDN Ankama mis en cache dans data/items_cdn/<version>/. Ce script ne
télécharge rien : lancer d'abord le téléchargement une fois (voir CLAUDE.md).

Usage : python tools/build_site.py [--cdn data/items_cdn/1.94.3.65]
"""
import argparse
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np

import icones

RACINE = Path(__file__).resolve().parent.parent
RELEVES = RACINE / "data" / "releves"
CACHE_CDN = RACINE / "data" / "items_cdn"
SORTIE = RACINE / "docs" / "data.json"
PLANCHE = RACINE / "docs" / "icons.jpg"

# Rareté affichée dans l'HDV -> baseParameters.rarity du CDN.
RARETES = {"Commun": 0, "Inhabituel": 1, "Rare": 2, "Mythique": 3,
           "Légendaire": 4, "Relique": 5, "Souvenir": 6, "Épique": 7}


def lire(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def libelle_filtre(f):
    return f"{f['type']} · {f['rarete']} · Niv. {f['niveau_min']}–{f['niveau_max']}"


def dossier_cdn(arg):
    if arg:
        return Path(arg)
    versions = sorted(p for p in CACHE_CDN.iterdir() if p.is_dir()) if CACHE_CDN.exists() else []
    if not versions:
        sys.exit("Aucun cache CDN dans data/items_cdn/. Le télécharger une fois (voir CLAUDE.md).")
    return versions[-1]


def valeurs(params, niveau):
    """Les paramètres vont par paires (base, gain par niveau) : [#1], [#2], [#3]…"""
    return [params[i] + params[i + 1] * niveau for i in range(0, len(params) - 1, 2)]


def nombre(v):
    return str(int(v)) if float(v).is_integer() else str(v).replace(".", ",")


def texte_effet(action, params, niveau):
    """Rend la description française d'un effet, ou None si le gabarit n'est pas géré.

    On ne gère que les gabarits dont on est sûr ; les autres sont comptés et
    signalés plutôt que traduits au hasard.
    """
    if action is None:
        return None
    gab = re.sub(r"^\[#charac [A-Z_]+\]\s*", "", action["description"]["fr"])
    v = valeurs(params, niveau)
    # « Maîtrise / Résistance sur N éléments » : [~3] = la 3e valeur existe.
    m = re.fullmatch(r"\{\[~3\]\?\[#1\] (\w+) \[#3\]:\[#1\] \w+ sur \[#2\] élément\{\[>2\]\?s:\}\}", gab)
    if m:
        if len(v) >= 3 or len(v) < 2:
            return None
        n = int(v[1])
        return f"{nombre(v[0])} {m.group(1)} sur {n} élément{'s' if n > 1 else ''}"
    if "[#1]" in gab and not re.search(r"[{}]|\[#[2-9]", gab) and v:
        return gab.replace("[#1]", nombre(v[0]))
    return None


def singulier(titre):
    """« Anneau{[~1]?x:} » -> « Anneau » ; « An{[~1]?éis:el} » -> « Anel »."""
    return re.sub(r"\{\[~1\]\?[^:}]*:([^}]*)\}", r"\1", titre)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cdn", help="dossier du cache CDN (par défaut : la version la plus récente)")
    ap.add_argument("--avec-fiches", "--avec-stats", dest="avec_fiches", action="store_true",
                    help="écrit aussi les caractéristiques et la description des objets dans "
                         "docs/data.json. Désactivé par défaut : docs/ est publié, et la licence "
                         "du CDN Ankama n'a pas encore été vérifiée (voir CLAUDE.md).")
    args = ap.parse_args()

    fichiers = sorted(RELEVES.glob("*.json"))
    if not fichiers:
        sys.exit("Aucun relevé dans data/releves/.")
    releves = [lire(f) for f in fichiers]
    releves.sort(key=lambda r: (r["date"], r["recherche"]))

    # Index des objets dans l'ordre de première apparition (= cases de icons.jpg).
    noms, index, cles = [], {}, {}
    sortie_releves = []
    for r in releves:
        offres = []
        for o in r["offres"]:
            if o["nom"] not in index:
                index[o["nom"]] = len(noms)
                noms.append(o["nom"])
            cles.setdefault(o["nom"], (o["niveau"], RARETES.get(r["filtres"]["rarete"])))
            offres.append([index[o["nom"]], o["niveau"], o["quantite"], o["prix"]])
        sortie_releves.append({"date": r["date"], "filtre": libelle_filtre(r["filtres"]), "offres": offres})

    # Fiches officielles.
    cdn = dossier_cdn(args.cdn)
    items = lire(cdn / "items.json")
    actions = {a["definition"]["id"]: a for a in lire(cdn / "actions.json")}
    types = {t["definition"]["id"]: singulier(t["title"]["fr"]) for t in lire(cdn / "equipmentItemTypes.json")}
    par_nom = {}
    for it in items:
        par_nom.setdefault(it["title"]["fr"], []).append(it)

    fiches, problemes, non_traduits = [], [], {}
    for nom in noms:
        niveau, rarete = cles[nom]
        cands = [it for it in par_nom.get(nom, [])
                 if it["definition"]["item"]["level"] == niveau
                 and (rarete is None or it["definition"]["item"]["baseParameters"]["rarity"] == rarete)]
        if len(cands) != 1:
            problemes.append(f"{nom} (niv. {niveau}) : {len(cands)} correspondance(s) dans le CDN")
            fiches.append(None)
            continue
        d = cands[0]["definition"]
        stats, caches = [], 0
        for e in d["equipEffects"]:
            ed = e["effect"]["definition"]
            t = texte_effet(actions.get(ed["actionId"]), ed["params"], d["item"]["level"])
            if t is None:
                caches += 1
                non_traduits[ed["actionId"]] = non_traduits.get(ed["actionId"], 0) + 1
            else:
                stats.append(t)
        fiche = {"id": d["item"]["id"], "gfx": d["item"]["graphicParameters"]["gfxId"],
                 "type": types.get(d["item"]["baseParameters"]["itemTypeId"], "")}
        if args.avec_fiches:
            fiche["stats"] = stats
            if caches:
                fiche["caches"] = caches
            desc = " ".join((cands[0].get("description") or {}).get("fr", "").split())
            if desc:
                fiche["desc"] = desc
        fiches.append(fiche)

    if problemes:
        print("Noms sans correspondance unique dans le CDN (fiche laissée vide) :")
        for p in problemes:
            print("  -", p)
    if non_traduits and args.avec_fiches:
        detail = ", ".join(f"action {k} ×{n}" for k, n in sorted(non_traduits.items()))
        print(f"Effets non traduits (non affichés) : {detail}")

    # Planche d'icônes : case i = objet i. Une icône absente laisse une case noire.
    t, c = icones.TAILLE, icones.COLONNES
    planche = np.zeros((-(-len(noms) // c) * t, c * t, 3), np.uint8)
    manquantes = []
    for i, nom in enumerate(noms):
        img = cv2.imread(str(icones.fichier(nom)))
        if img is None:
            manquantes.append(nom)
            continue
        planche[(i // c) * t:(i // c + 1) * t, (i % c) * t:(i % c + 1) * t] = img
    ok, jpg = cv2.imencode(".jpg", planche, [cv2.IMWRITE_JPEG_QUALITY, icones.QUALITE_JPEG])
    PLANCHE.write_bytes(jpg.tobytes())
    if manquantes:
        print(f"{len(manquantes)} icône(s) absente(s) de data/icones/ (case noire) : " + ", ".join(manquantes))

    data = {"cols": c, "size": t, "items": noms, "releves": sortie_releves,
            "cdn": cdn.name, "fiches": fiches}
    SORTIE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{SORTIE.relative_to(RACINE)} : {len(noms)} objets, {len(releves)} relevé(s), "
          f"{sum(f is not None for f in fiches)} fiches CDN (version {cdn.name}), "
          f"caractéristiques et descriptions {'incluses' if args.avec_fiches else 'non incluses'}.")


if __name__ == "__main__":
    main()
