"""Prototype : repère chaque page stable de l'HDV dans une vidéo et découpe les lignes.

Usage : python tools/detect_pages.py chemin/video.mp4 dossier_sortie

Sortie :
  dossier_sortie/page_XXX.png        une image nette par page de l'HDV
  dossier_sortie/icons/pXXX_lYY.png  l'icône de chaque ligne

Les coordonnées ci-dessous valent pour une capture de la fenêtre HDV en 1276x950.
Elles doivent passer dans config.json (voir CLAUDE.md, tâche « Coordonnées »).
"""
import sys
from pathlib import Path

import cv2

LIST_ROI = (345, 890, 380, 1255)   # y0, y1, x0, x1 de la zone des lignes
ROW_Y0, ROW_STEP, ROWS = 378, 60, 9  # centre de la 1re ligne, pas, lignes par page
ICON_X = (387, 439)
DIFF_THRESHOLD = 2.0                 # écart moyen de gris au-delà duquel la page a changé
MIN_STABLE_FRAMES = 4                # une page doit rester affichée au moins 4 images


def roi(frame):
    y0, y1, x0, x1 = LIST_ROI
    return cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)


def main(video, out):
    out = Path(out)
    (out / "icons").mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(video)
    frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    segs, start = [], 0
    for k in range(1, len(frames)):
        if cv2.absdiff(roi(frames[k]), roi(frames[k - 1])).mean() > DIFF_THRESHOLD:
            segs.append((start, k - 1))
            start = k
    segs.append((start, len(frames) - 1))

    n = 0
    prev = None
    for a, b in segs:
        if b - a + 1 < MIN_STABLE_FRAMES:
            continue
        f = frames[(a + b) // 2]
        g = roi(f)
        # même page affichée deux fois (souris qui bouge sur la dernière page) : on l'ignore
        if prev is not None and cv2.absdiff(g, prev).mean() < DIFF_THRESHOLD:
            continue
        prev = g
        n += 1
        cv2.imwrite(str(out / f"page_{n:03d}.png"), f)
        for k in range(ROWS):
            y = ROW_Y0 + ROW_STEP * k
            icon = f[y - 25:y + 25, ICON_X[0]:ICON_X[1]]
            if icon.std() > 15:  # une ligne vide est un fond uni, sans détail
                cv2.imwrite(str(out / "icons" / f"p{n:03d}_l{k + 1:02d}.png"), icon)
    print(f"{n} pages détectées")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
