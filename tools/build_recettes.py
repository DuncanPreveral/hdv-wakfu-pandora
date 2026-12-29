"""Génère docs/recettes.json (lu par docs/craft.html) depuis le cache CDN local.

Ne garde que ce dont le calculateur a besoin : noms français, niveau, rareté,
numéro d'icône, recettes.
Ne télécharge rien : lancer d'abord tools/maj_cdn.py. À relancer après une mise à jour du jeu.

Usage : python tools/build_recettes.py [--cdn data/items_cdn/1.94.3.65]
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CACHE = RACINE / "data" / "items_cdn"
SORTIE = RACINE / "docs" / "recettes.json"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--cdn", type=Path)
    dossier = ap.parse_args().cdn
    if not dossier:
        versions = [p for p in CACHE.iterdir() if (p / "recipes.json").exists()] if CACHE.exists() else []
        if not versions:
            sys.exit("Recettes absentes du cache : lancer d'abord python tools/maj_cdn.py.")
        dossier = max(versions, key=lambda p: [int(x) for x in p.name.split(".")])

    def lire(nom):
        return json.loads((dossier / f"{nom}.json").read_text(encoding="utf-8"))

    objets = {}
    for x in lire("jobsItems"):
        d = x["definition"]
        objets[d["id"]] = [d["id"], (x.get("title") or {}).get("fr") or f"Objet {d['id']}",
                           d.get("level", 0), d.get("rarity", 0), 0,
                           d["graphicParameters"]["gfxId"]]
    for x in lire("items"):
        d = x["definition"]["item"]
        objets[d["id"]] = [d["id"], (x.get("title") or {}).get("fr") or f"Objet {d['id']}",
                           d.get("level", 0), d["baseParameters"]["rarity"], 1,
                           d["graphicParameters"]["gfxId"]]

    metiers = {c["definition"]["id"]: c["title"]["fr"] for c in lire("recipeCategories")}
    ingredients = defaultdict(list)
    for x in sorted(lire("recipeIngredients"), key=lambda x: x["ingredientOrder"]):
        ingredients[x["recipeId"]] += [x["itemId"], x["quantity"]]
    produits = {x["recipeId"]: x for x in lire("recipeResults")}
    recettes = []
    for r in lire("recipes"):
        p = produits.get(r["id"])
        if p and ingredients[r["id"]]:
            recettes.append([r["id"], metiers.get(r["categoryId"], "?"), r["level"], r["upgradeItemId"],
                             p["productedItemId"], p["productedItemQuantity"], ingredients[r["id"]]])

    utiles = {i for r in recettes for i in [r[3], r[4], *r[6][::2]]} & set(objets)
    noms = {objets[i][1] for i in utiles}
    # Toutes les raretés d'un objet fabricable ; pour les autres équipements, le nom seul,
    # afin de ne pas les confondre avec un objet au nom proche.
    gardes = [o for o in objets.values() if o[0] in utiles or (o[4] and o[1] in noms)]
    noms = {o[1] for o in gardes}
    autres = sorted({o[1] for o in objets.values() if o[4] and o[1] not in noms})
    SORTIE.write_text(json.dumps({"version": dossier.name, "objets": gardes, "recettes": recettes, "autres": autres},
                                 ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(recettes)} recettes, {len(gardes)} objets → {SORTIE.name} ({SORTIE.stat().st_size // 1024} Ko)")


if __name__ == "__main__":
    main()
