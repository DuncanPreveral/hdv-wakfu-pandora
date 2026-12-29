# HDV Wakfu — suivi des prix

Site web statique, gratuit, qui montre les prix de l'hôtel de vente (HDV) de WAKFU
et leur évolution dans le temps. Les prix sont relevés à partir d'**enregistrements
d'écran** faits à la main par le propriétaire du projet (Duncan). Le site est destiné
à un petit groupe d'amis et hébergé sur **GitHub Pages**.

Langue du projet : **français** (interface, commentaires, messages de commit).

## Objectif

1. Transformer une vidéo de l'HDV en un relevé daté (JSON) de façon fiable.
2. Afficher sur le site, pour chaque objet : son icône, son prix le plus bas, ses offres
   présentées comme dans l'HDV, et une courbe de l'évolution de son prix.
3. Publier le site gratuitement, et rendre l'ajout d'un relevé aussi simple
   qu'une commande, suivie d'un `git push`.

## Règles à ne jamais enfreindre

- **Aucune interaction avec le jeu.** Pas de bot, de macro, de clic automatique, de lecture
  de la mémoire du client ou d'interception réseau. Les données viennent uniquement de
  vidéos enregistrées pendant que Duncan parcourt l'HDV à la main. C'est ce qui garde
  le projet dans le cadre des CGU d'Ankama.
- Pas d'utilisation de l'API d'authentification d'Ankama (`haapi.ankama.com`) ni d'aucun
  identifiant de compte.
- Aucune fonctionnalité liée à la vente de kamas contre de l'argent réel.
- Le site affiche une mention « WAKFU est une marque d'Ankama ; site non officiel ».
- Les données officielles du CDN Ankama (voir plus bas) sont soumises à la « Licence
  d'utilisation de données WAKFU » (v. 1 du 11/03/2019, lien « ici » du sujet
  https://www.wakfu.com/fr/forum/590-outils/416762-donnee-json), relue le 29/12/2026 :
  usage personnel et **non commercial** pour un site ou une appli de fan ; ni cession ni
  sous-licence des données ; retrait immédiat si Ankama le demande. Chaque page affiche
  « WAKFU MMORPG : © 2012-[année en cours] Ankama Studio. Tous droits réservés. »
  Donc : ni publicité, ni dons, ni vente, et jamais les fichiers bruts du CDN dans le dépôt.
- Ne jamais inventer une valeur. Une ligne illisible est signalée et laissée vide,
  sans prix deviné.

## Structure du dépôt

```
CLAUDE.md
config.json                 # coordonnées de capture (à créer, voir Tâches)
data/
  releves/                  # 1 fichier JSON par relevé, jamais modifié après validation
    2026-12-21_equipements-legendaire-156-170.json
  items_cdn/                # cache local des JSON officiels Ankama (ignoré par git)
  icones/                   # 1 PNG 48×48 par objet, écrit par releve.py, jamais remplacé
videos/                     # vidéos brutes (ignorées par git, trop lourdes)
tools/
  detect_pages.py           # prototype : pages stables + découpe des icônes
  enregistrer.py            # filme la fenêtre de l'HDV (Ctrl+F9) → videos/
  releve.py                 # vidéo → relevé JSON (+ icônes des nouveaux objets)
  build_site.py             # relevés + icônes → docs/data.json et docs/icons.jpg
  build_recettes.py         # cache CDN → docs/recettes.json
  icones.py                 # noms de fichiers des icônes, taille de la planche
  gabarit_entete.png        # en-tête des colonnes, sert à recaler une vidéo décalée
docs/                       # ce que GitHub Pages sert
  index.html
  data.json                 # agrégat de tous les relevés, généré
  icons.jpg                 # planche d'icônes, générée
  craft.html                # calcul de craft : capture → ressources (voir plus bas)
  craft-moteur.js           # calcul des recettes et rapprochement des noms
  craft-ocr.js              # lecture de la capture dans le navigateur (worker)
  recettes.json             # recettes et noms officiels, généré par tools/build_recettes.py
  ocr/                      # modèles PP-OCRv6 « tiny » (Apache 2.0)
```

## Format d'un relevé (`data/releves/*.json`)

```json
{
  "date": "2026-12-21",
  "recherche": "equipements-legendaire-156-170",
  "filtres": {"type": "Équipements", "rarete": "Légendaire",
              "niveau_min": 156, "niveau_max": 170, "tri": "Les moins chers"},
  "total_affiche": 254,
  "pages": 29,
  "offres": [{"page": 1, "nom": "Porte-bonheur Patapoutre épanoui",
              "niveau": 170, "quantite": 1, "prix": 15000000}]
}
```

- `recherche` identifie une recherche HDV donnée. Une courbe n'a de sens qu'entre
  relevés de la **même** recherche.
- `prix` est le prix affiché dans l'HDV, en kamas, sans séparateur. On ne sait pas
  encore s'il s'agit du prix unitaire ou du prix du lot quand `quantite > 1` : ne pas
  calculer de prix unitaire tant que ce n'est pas vérifié en jeu.

## Format actuel de `docs/data.json` (lu par `docs/index.html`)

```json
{"cols": 15, "size": 48, "items": ["nom 0", "nom 1"],
 "releves": [{"date": "2026-12-21", "filtre": "Équipements · Légendaire · Niv. 156–170",
              "offres": [[index_item, niveau, quantite, prix]]}]}
```

- `items[i]` est un nom d'objet. Son icône est la case `i` de `icons.jpg`, une planche
  de `cols` colonnes de cases de `size`×`size` px.
- Champs ajoutés par `tools/build_site.py` : `"cdn": "1.94.3.65"` (version du cache CDN)
  et `"fiches"`, parallèle à `items` : `{"id", "gfx", "type", "stats": ["272 PV", …], "desc",
  "caches": n}` (ou `null` si aucune correspondance unique). `caches` compte les effets
  dont le gabarit n'est pas encore traduit (action 39 pour l'instant) : ils ne sont pas
  affichés plutôt que devinés. Un champ optionnel `"icones"` (adresse de base, suivie de
  `gfx` + `.png`) active les icônes officielles ; absent, la page garde `icons.jpg`.
  Décision du 21/12/2026 : on garde les icônes découpées dans la vidéo.
- `stats`, `caches` et `desc` (description) ne sont écrits qu'avec `python tools/build_site.py --avec-fiches`.
  Par défaut, ils sont absents (décision du 21/12/2026) : `docs/` est public, et la
  licence du CDN n'a pas encore été vérifiée. Sans `stats` ni `desc`, la page masque la section
  « Description et caractéristiques » et l'infobulle.
- Correspondance nom → objet CDN : nom français + niveau + rareté du filtre
  (Légendaire = `rarity` 4). Le nom seul ne suffit pas : beaucoup d'objets existent
  en Mythique et en Légendaire sous le même nom.
- La page calcule toute seule le prix mini par relevé et la variation entre deux relevés.

## Pipeline vidéo → relevé

La vidéo est une capture de la **fenêtre de l'HDV seule**, qui passe d'une page à la
suivante à un rythme d'environ une seconde par page.

**Enregistrement** (`tools/enregistrer.py`) : tourne en arrière-plan, démarré avec Windows
(raccourci « Enregistreur HDV » du dossier Démarrage). **Ctrl+F9** filme puis arrête,
**Ctrl+Maj+F9** ferme l'enregistreur. Il ne filme jamais de lui-même : Duncan utilise aussi
l'HDV pour son usage personnel. Au signal, il repère l'HDV avec `tools/gabarit_entete.png` et
filme cette zone seule, sans curseur et sans perte (en crf 16, l'OCR perdait une quantité).
Il n'envoie rien au jeu : les pages se tournent à la main. Chaque vidéo finie ajoute une
ligne `VIDEO=…` à `videos/enregistreur.log`. Quand Duncan demande d'analyser ses vidéos,
prendre celles de `videos/` qui n'ont pas encore de relevé. Leur nom reprend la dernière
recherche connue : vérifier dans l'image que les filtres sont bien ceux-là.

1. **Détection des pages** (`tools/detect_pages.py`) : on compare la zone des lignes
   d'une image à la suivante. Un segment stable d'au moins 4 images correspond à une
   page, et on garde l'image du milieu. Si une infobulle passe devant une ligne à cet instant
   (28/12 : 850 000 lu 8 500), `releve.py` remplace cette ligne par la médiane de 9 images
   de la page. Ne pas l'appliquer partout : l'OCR du 22/12 y perdait deux lignes.
2. **Lecture des lignes** par OCR. Chaque page a
   9 lignes (la dernière peut en avoir moins). Colonnes à lire : nom, niveau,
   quantité, prix. Lire aussi le numéro « Page X / N » et le total « N Objets ».
   Choix (21/12/2026) : **Tesseract 5.4** (`winget install UB-Mannheim.TesseractOCR`,
   puis `fra.traineddata` de `tessdata_best` dans `~/tessdata`), image agrandie ×3 et
   binarisée (Otsu). Chiffres en `eng` avec liste blanche `0-9`, noms en `fra`.
   Sur la vidéo de référence : niveaux, quantités et prix lus sans erreur. Côté noms,
   25 erreurs sur 254 (apostrophe ’, « Griîfue », « CŒil », nom coupé par la colonne),
   toutes corrigées par l'étape 3. La colonne prix doit s'arrêter avant le symbole
   kamas (x 1176), sinon il est lu comme un chiffre.
3. **Correction des noms** : rapprocher chaque nom lu de la liste officielle des noms
   français de `items.json` (CDN), par correspondance approximative. Signaler tout
   nom dont la correspondance est faible.
4. **Contrôles obligatoires avant d'enregistrer un relevé** :
   - le nombre de lignes lues est égal au total « N Objets » affiché ;
   - les numéros de page vont de 1 à N, sans trou ni doublon ;
   - les prix respectent l'ordre de tri affiché d'une ligne à l'autre, pages comprises
     (sur la vidéo de référence ils décroissent ; vérifier le sens sur chaque vidéo).
     Le tri n'est actif que si l'en-tête « Prix » porte une flèche ▼. La pastille
     « Les moins chers » ne suffit pas : sur la vidéo du 21/12 à 15 h 23, sans flèche,
     la liste n'était pas triée et le relevé a été refusé. Cliquer sur « Prix » avant
     d'enregistrer ;
   - les prix sont des entiers positifs.
   Si un contrôle échoue, ne rien écrire et afficher les lignes en cause.
5. **Icônes** : découpées dans l'image de la page, à gauche de chaque ligne.
   La quantité est incrustée dans l'icône, c'est normal. `releve.py` écrit l'icône de
   chaque objet jamais vu dans `data/icones/<nom-simplifie>.png` (première apparition),
   sans jamais remplacer une icône existante.
6. **Génération du site** : `tools/build_site.py` relit tous les relevés et régénère
   `docs/data.json`, puis assemble `docs/icons.jpg` depuis `data/icones/` (case i =
   objet i ; une icône absente laisse une case noire et est signalée).

### Coordonnées (pour une capture de 1276×950)

| Élément | Position |
|---|---|
| Zone des lignes | y 345→890, x 380→1255 |
| Centre de la ligne 1, puis pas | y = 378, puis +60 par ligne |
| Icône | x 387→439, centre de ligne ±25 px |
| Nom | x ≈ 445→715 |
| Niveau | x ≈ 715→770 |
| Quantité | x ≈ 960→1050 |
| Prix | x ≈ 1040→1176 (sans le symbole kamas) |
| « Page X / N » | y ≈ 900→935, x ≈ 1070→1180 |
| « N Objets » | y ≈ 235→265, x ≈ 378→500 |

Ces valeurs sont dans `config.json`. La capture n'est jamais tout à fait au même
cadrage (22/12 : 1270×952, fenêtre décalée de −4, −3 px) : `releve.py` cherche
l'en-tête des colonnes (`tools/gabarit_entete.png`) dans la 1re image, en déduit le
décalage et recale toutes les images. Il refuse la vidéo si l'en-tête est introuvable
ou si une zone lue sort de l'image. Une fenêtre de taille vraiment différente
(interface agrandie) demanderait d'autres coordonnées.

## Données officielles Ankama (CDN)

- Version actuelle : `https://wakfu.cdn.ankama.com/gamedata/config.json` → `{"version": "…"}`
- Fichiers : `https://wakfu.cdn.ankama.com/gamedata/{version}/{type}.json`
  (types documentés : `items`, `actions`, `equipmentItemTypes`, `itemProperties`, `states`).
- Ankama demande de **télécharger les fichiers une fois et de les garder en cache**,
  sans interroger le CDN à chaque utilisation. `items.json` dépasse 20 Mo : il n'est
  jamais chargé par le site, seulement par les scripts, depuis `data/items_cdn/`.
- Utilité : corriger les noms lus par l'OCR, et ajouter l'ID officiel, le type et
  le niveau de chaque objet.
- Icônes officielles : `https://static.ankama.com/wakfu/portal/game/item/{64|115}/{gfxId}.png`
  existe (vérifié le 21/12/2026), mais le serveur répond **403 quand la page vient d'un
  autre site** (contrôle du Referer). Ne pas contourner ce blocage (`referrerpolicy`,
  proxy…). Les seules options propres : copier les icônes dans le dépôt après avoir vérifié
  la licence, ou garder les icônes découpées.

## Le site

- 100 % statique : HTML, CSS et JS sans framework ni étape de build, aucun serveur.
  Tout ce que le site affiche vient de `data.json` et `icons.jpg`.
- Thème sombre aux tons sarcelle, inspiré de la fenêtre de l'HDV.
  Polices Alegreya (titres) et Nunito Sans (texte).
- Doit rester lisible sur téléphone, car les amis le consulteront surtout depuis
  leur mobile.
- Échapper tout texte venant des données avant de l'insérer dans le HTML.

## Page « Calcul de craft » (`docs/craft.html`)

- Porte dans le navigateur l'appli locale `../CalculCraft` (Python). Tout se passe sur
  l'appareil : la capture n'est jamais envoyée. Réglages, stock et historique sont dans
  le `localStorage` (clé `craft-wakfu`).
- `recettes.json` est un extrait des données du CDN Ankama : voir la règle sur la licence
  (plus haut).
- Icônes : chargées depuis le dépôt de fans Vertylo/wakassets (décision de Duncan du
  29/12/2026). Elles sont © Ankama et la licence des données ne les couvre pas : si Ankama
  le demande, mettre `ICONES=''` dans `craft.html`. Ne pas les copier dans le dépôt.
- Après une mise à jour du jeu : `python tools/maj_cdn.py`, puis `python tools/build_recettes.py`.
- L'OCR n'est chargé qu'à la première capture (modèles dans `docs/ocr/`, moteur
  onnxruntime-web 1.31.1 depuis jsDelivr).
- Rareté devinée d'après le mot, sinon le niveau, sinon la couleur du nom : toujours
  modifiable par l'utilisateur.

## Hébergement (GitHub Pages)

1. Dépôt GitHub public, par exemple `hdv-wakfu`.
2. Settings → Pages → Source « Deploy from a branch », branche `main`, dossier `/docs`
   (GitHub Pages ne propose que `/` ou `/docs` : le site est donc dans `docs/`).
3. Le site est en ligne sur `https://<pseudo>.github.io/hdv-wakfu/`.
4. `.gitignore` : `videos/`, `data/items_cdn/`, fichiers temporaires d'extraction.

## Commandes cibles

```
python tools/maj_cdn.py        # rare : 1 requête si la version est déjà en cache
python tools/enregistrer.py --installer   # une seule fois : démarre avec Windows
python tools/releve.py videos/xxx.mp4 --date 2026-12-28 --recherche equipements-legendaire-156-170
python tools/build_site.py
git add data docs && git commit -m "Relevé du 28/12" && git push
```

## Tâches, dans l'ordre

1. Créer `.gitignore`, `config.json` et le dépôt GitHub, puis mettre le site en ligne
   tel quel.
2. Écrire `tools/releve.py` (détection des pages + OCR + contrôles + écriture du JSON).
   Le valider sur la vidéo du 21/12 : il doit retrouver exactement les 254 lignes
   de `data/releves/2026-12-21_…json`, qui a été vérifié ligne par ligne.
   **Fait le 21/12/2026** : la sortie sur `videos/2026-12-21_equipements-legendaire-156-170.mp4`
   est identique, octet par octet, au relevé de référence (environ 2 min 20 s).
3. Écrire `tools/build_site.py`, qui doit reproduire `docs/data.json` à l'identique
   à partir du seul relevé existant.
4. Gérer plusieurs recherches (une par catégorie HDV) : sélecteur sur le site, et
   courbes calculées par recherche.
5. Ajouter au site les ID et types officiels venant du CDN.
6. Une icône par fichier dans `data/icones/`, planche régénérée par `build_site.py`.
   **Fait le 22/12/2026.** Plus tard, si utile : servir les PNG directement plutôt
   qu'une planche.

## Objectif d'analyse : spéculer dans la tranche

But de Duncan (21/12/2026) : repérer les meilleurs objets de la tranche pour acheter
sous le prix habituel et revendre.

- Rythme : **deux relevés par semaine**, même recherche, si possible à la même heure.
- Taxe HDV (`config.json` → `hdv`) : **1,67 % pour 7 jours, 2,5 % pour 14 jours,
  5 % pour 28 jours**, en % du prix de mise en vente, payée même sans vente.
  Remettre en vente = repayer. Les calculs utilisent 7 jours par défaut.
- Critères d'un bon candidat, par ordre d'importance : il se vend (offres qui
  disparaissent d'un relevé à l'autre, journal des ventes), son prix varie, il est
  sous sa médiane des derniers relevés, la marge couvre la taxe.
- Un objet à vendeur unique est souvent un **mauvais** candidat (peu liquide). Les bons
  candidats ont un vrai marché : plusieurs vendeurs, prix proches.
- Constat sur le relevé du 21/12 : les stats seules ne prédisent pas le prix (le type
  d'objet pèse beaucoup plus). Ne pas classer les objets sur leurs stats.
- Score de spéculation : à écrire dans `build_site.py` après 4 relevés. Chaque note
  doit être expliquée (écart à la médiane, offres disparues, marge après taxe).
- Offres disparues : une offre peut disparaître parce qu'elle est **vendue, retirée ou
  expirée**. Durées de mise en vente : 7, 14 ou 28 jours, donc aucune offre n'expire
  moins de 7 jours après sa mise en vente. Identifiant d'une offre : (objet, quantité,
  prix), puisque l'HDV ne montre pas le vendeur. Classement d'une disparition :
  - offre absente au relevé A, présente au relevé B, disparue au relevé C avec
    C ≤ A + 7 jours → pas une expiration : « vendue ou retirée » ;
  - même objet et même quantité revenus à un autre prix → « prix modifié » ;
  - offre identique revenue → « remise en vente » ;
  - offre déjà là au premier relevé, ou C > A + 7 jours → « âge inconnu ».
  Vente et retrait ne se distinguent jamais : ne jamais écrire « vendue » seul.
  D'où des relevés espacés de **3,5 jours au plus** (deux par semaine).
- Avant cela, le site peut montrer les « achats-reventes immédiats » : écart entre la
  1re et la 2e offre à quantité égale, marge = 2e prix − 1 − 1re − taxe sur la revente.

## Manière de travailler

- Avant de modifier le pipeline, le relancer sur la vidéo de référence et comparer
  le résultat au relevé du 21/12.
- Ne jamais modifier un relevé validé dans `data/releves/`. Une correction passe
  par un nouveau fichier ou par un commit explicite qui dit ce qui a changé.
- Commits courts, en français.
