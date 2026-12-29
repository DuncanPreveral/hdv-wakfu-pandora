"""Enregistre la fenêtre de l'HDV au signal d'une touche, puis publie le relevé sur le site.

Le script reste en arrière-plan et ne fait rien tant que la touche n'est pas pressée :
  Ctrl+F9          commence à filmer, puis arrête (autant de fois que voulu)
  Ctrl+Maj+F9      ferme l'enregistreur

Usage :
  python tools/enregistrer.py --installer      # démarre avec Windows, sans fenêtre
  python tools/enregistrer.py --desinstaller   # ne démarre plus avec Windows
  python tools/enregistrer.py                  # dans un terminal (Ctrl+C pour fermer)
  Options : --touche F10 (avec Ctrl), --recherche equipements-legendaire-156-170

Au signal, il repère l'HDV à l'écran grâce à l'en-tête des colonnes
(tools/gabarit_entete.png) et filme cette zone seule, sans le curseur ni le son.
À l'arrêt, tools/publier.py lit la vidéo, régénère le site, commite et pousse, en
arrière-plan (quelques minutes). On peut filmer de nouveau pendant ce temps.
Avec --sans-publier, il se contente de garder la vidéo.
Tous les messages vont dans videos/enregistreur.log.

Il ne fait que regarder l'écran : aucune touche ni aucun clic n'est envoyé au jeu.
Les pages de l'HDV se tournent à la main (voir CLAUDE.md, règles).

Signaux sonores : aigu = ça filme, grave = c'est arrêté, trois notes montantes = relevé
publié, double grave = échec (HDV introuvable, ou relevé refusé : voir le journal).

Prérequis : Windows, ffmpeg, pip install opencv-python pillow.
"""
import argparse
import ctypes
import json
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import winsound
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import ImageGrab

RACINE = Path(__file__).resolve().parent.parent
VIDEOS = RACINE / "videos"
RELEVES = RACINE / "data" / "releves"
JOURNAL = VIDEOS / "enregistreur.log"

IMAGES_PAR_SECONDE = 30
DUREE_MAX = 600            # secondes : filet de sécurité si l'arrêt est oublié

WM_HOTKEY, PM_REMOVE, QS_HOTKEY = 0x0312, 1, 0x0080
MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0002, 0x0004, 0x4000
FILMER, FERMER = 1, 2      # identifiants des deux raccourcis
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
user32 = ctypes.WinDLL("user32", use_last_error=True)


def dire(texte):
    """Écrit dans le journal, et dans le terminal s'il y en a un (pythonw n'en a pas)."""
    with JOURNAL.open("a", encoding="utf-8") as j:
        j.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {texte}\n")
    if sys.stdout:
        print(texte)


def bip_echec():
    for _ in range(2):
        winsound.Beep(300, 150)


# ---------------------------------------------------------------- écran

def localiser_hdv(cfg):
    """Zone (x, y, largeur, hauteur) de l'HDV à l'écran, ou None, et le score trouvé."""
    g, cap = cfg["gabarit_entete"], cfg["capture"]
    ecran = cv2.cvtColor(np.array(ImageGrab.grab(all_screens=True).convert("RGB")), cv2.COLOR_RGB2BGR)
    gab = cv2.imdecode(np.fromfile(RACINE / g["fichier"], np.uint8), cv2.IMREAD_COLOR)
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(ecran, gab, cv2.TM_CCOEFF_NORMED))
    if score < g["score_min"]:
        return None, score
    # Même cadrage que config.json, sans dépasser de l'écran (releve.py recale le reste).
    haut_ecran, larg_ecran = ecran.shape[:2]
    x0, y0 = max(0, x - g["x0"]), max(0, y - g["y0"])
    x1 = min(larg_ecran, x - g["x0"] + cap["largeur"])
    y1 = min(haut_ecran, y - g["y0"] + cap["hauteur"])
    larg, haut = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2      # H.264 veut des tailles paires
    # L'origine de l'image est le coin de l'écran le plus en haut à gauche, pas l'écran principal.
    return (x0 + user32.GetSystemMetrics(SM_XVIRTUALSCREEN),
            y0 + user32.GetSystemMetrics(SM_YVIRTUALSCREEN), larg, haut), score


def lancer_ffmpeg(ffmpeg, region, fichier, journal):
    # Sans perte (-qp 0) : compressée en crf 16, la vidéo de référence perdait une quantité à l'OCR.
    x, y, larg, haut = region
    return subprocess.Popen(
        [ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
         "-f", "gdigrab", "-draw_mouse", "0", "-framerate", str(IMAGES_PAR_SECONDE),
         "-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{larg}x{haut}", "-i", "desktop",
         "-t", str(DUREE_MAX), "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mp4", str(fichier)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=journal,
        creationflags=subprocess.CREATE_NO_WINDOW)


# ---------------------------------------------------------------- touches

def attendre_touche(proc=None):
    """Attend un raccourci et renvoie FILMER ou FERMER ; renvoie None si ffmpeg (proc)
    s'est terminé avant. Le script dort entre-temps, sans consommer de processeur."""
    msg = wintypes.MSG()
    while True:
        if user32.PeekMessageW(ctypes.byref(msg), None, WM_HOTKEY, WM_HOTKEY, PM_REMOVE):
            return msg.wParam
        if proc is not None and proc.poll() is not None:
            return None
        user32.MsgWaitForMultipleObjects(0, None, False, 500, QS_HOTKEY)


# ---------------------------------------------------------------- enregistrement

def derniere_recherche():
    rel = sorted(RELEVES.glob("*.json"))
    return json.loads(rel[-1].read_text(encoding="utf-8"))["recherche"] if rel else "sans-nom"


def filmer(ffmpeg, recherche, a_publier):
    """Filme l'HDV jusqu'au prochain raccourci. Renvoie ce raccourci (None si aucun)."""
    cfg = json.loads((RACINE / "config.json").read_text(encoding="utf-8"))
    region, score = localiser_hdv(cfg)
    if not region:
        dire(f"HDV introuvable à l'écran (score {score:.2f}) : la fenêtre doit être entière, "
             "visible et à sa taille habituelle.")
        bip_echec()
        return None

    recherche = recherche or derniere_recherche()
    debut = datetime.now()
    video = VIDEOS / f"{debut:%Y-%m-%d}_{recherche}.mp4"
    if video.exists():
        video = VIDEOS / f"{debut:%Y-%m-%d_%Hh%M%S}_{recherche}.mp4"
    partiel = video.with_suffix(".part")
    partiel.unlink(missing_ok=True)

    raccourci = None
    with tempfile.TemporaryFile() as journal:
        proc = lancer_ffmpeg(ffmpeg, region, partiel, journal)
        try:
            # ffmpeg met un instant à démarrer : le bip ne vient qu'une fois l'image capturée.
            limite = time.monotonic() + 10
            while proc.poll() is None and time.monotonic() < limite and not partiel.exists():
                time.sleep(0.05)
            if proc.poll() is None:
                dire(f"Ça filme ({region[2]}×{region[3]}).")
                winsound.Beep(1200, 150)
                raccourci = attendre_touche(proc)
                if raccourci is None:
                    dire(f"Enregistrement arrêté tout seul (limite : {DUREE_MAX // 60} min).")
        finally:
            if proc.poll() is None:
                try:
                    proc.communicate(b"q", timeout=60)      # « q » : ffmpeg termine proprement le fichier
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        journal.seek(0)
        erreurs = journal.read().decode("utf-8", "replace").strip()

    n = 0
    if proc.returncode == 0 and partiel.exists():
        partiel.replace(video)
        cap = cv2.VideoCapture(str(video))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
    if not n:
        dire(f"Échec de l'enregistrement (ffmpeg, code {proc.returncode}) : {erreurs[-1500:]}")
        bip_echec()
        return raccourci
    winsound.Beep(500, 250)
    dire(f"Vidéo enregistrée : {n / IMAGES_PAR_SECONDE:.0f} s, {video.stat().st_size / 1e6:.1f} Mo")
    dire(f"VIDEO={video.relative_to(RACINE).as_posix()}")
    a_publier.put(video)
    return raccourci


def publier_en_attente(a_publier):
    """Publie les vidéos une par une, dans l'ordre, jusqu'à recevoir None."""
    while (video := a_publier.get()) is not None:
        dire(f"Analyse de {video.name}…")
        try:
            r = subprocess.run([Path(sys.executable).with_name("python.exe"), RACINE / "tools" / "publier.py", video],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               encoding="utf-8", errors="replace",
                               creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
            dire(("PUBLIÉ" if r.returncode == 0 else "NON PUBLIÉ") + f" {video.name}\n" + r.stdout.strip())
            reussi = r.returncode == 0
        except Exception:
            dire(f"NON PUBLIÉ {video.name}\n" + traceback.format_exc())
            reussi = False
        if reussi:
            for note in (700, 900, 1200):
                winsound.Beep(note, 120)
        else:
            bip_echec()


# ---------------------------------------------------------------- démarrage avec Windows

def raccourci_demarrage():
    return (Path.home() / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup"
            / "Enregistreur HDV.lnk")


def installer(options):
    """Crée le raccourci dans le dossier Démarrage de Windows, puis lance l'enregistreur."""
    lien = raccourci_demarrage()
    q = lambda t: "'" + str(t).replace("'", "''") + "'"
    arguments = subprocess.list2cmdline([str(Path(__file__).resolve()), *options])
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    f"$l = (New-Object -ComObject WScript.Shell).CreateShortcut({q(lien)}); "
                    f"$l.TargetPath = {q(Path(sys.executable).with_name('pythonw.exe'))}; "
                    f"$l.Arguments = {q(arguments)}; $l.WorkingDirectory = {q(RACINE)}; $l.Save()"],
                   check=True)
    subprocess.run(["explorer", str(lien)])      # lancé par Windows : survit à ce terminal
    print(f"Installé : {lien}\nIl démarrera avec Windows. Journal : {JOURNAL}")


def desinstaller():
    raccourci_demarrage().unlink(missing_ok=True)
    print("Il ne démarrera plus avec Windows. S'il tourne encore, Ctrl+Maj+touche le ferme.")


# ---------------------------------------------------------------- programme

def main():
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    VIDEOS.mkdir(exist_ok=True)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--touche", default="F9", help="F1 à F11, pressée avec Ctrl (par défaut F9)")
    ap.add_argument("--recherche", help="par défaut, celle du dernier relevé")
    ap.add_argument("--sans-publier", action="store_true", help="garder la vidéo sans l'analyser")
    ap.add_argument("--installer", action="store_true", help="démarrer avec Windows")
    ap.add_argument("--desinstaller", action="store_true", help="ne plus démarrer avec Windows")
    args = ap.parse_args()

    touche = args.touche.upper()
    m = re.fullmatch(r"F([1-9]|1[01])", touche)      # F12 est réservée par Windows
    if not m:
        ap.error("--touche : F1 à F11.")
    if args.recherche and not re.fullmatch(r"[a-z0-9-]+", args.recherche):
        ap.error("--recherche : minuscules, chiffres et tirets seulement.")
    if args.desinstaller:
        return desinstaller()
    if args.installer:
        return installer([a for a in sys.argv[1:] if a != "--installer"])

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        dire("ffmpeg introuvable : winget install Gyan.FFmpeg")
        sys.exit(1)
    # Vrais pixels, même si l'affichage de Windows est agrandi (125 %, 150 %…).
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    vk = 0x6F + int(m.group(1))
    if not (user32.RegisterHotKey(None, FILMER, MOD_NOREPEAT | MOD_CONTROL, vk)
            and user32.RegisterHotKey(None, FERMER, MOD_NOREPEAT | MOD_CONTROL | MOD_SHIFT, vk)):
        dire(f"Ctrl+{touche} est déjà prise : l'enregistreur tourne déjà, ou un autre programme "
             "l'utilise (en choisir une autre avec --touche).")
        sys.exit(1)

    a_publier = queue.Queue()
    if not args.sans_publier:      # pas « daemon » : fermer l'enregistreur laisse finir la publication
        threading.Thread(target=publier_en_attente, args=(a_publier,)).start()
    dire(f"Prêt. Ctrl+{touche} : filmer / arrêter. Ctrl+Maj+{touche} : fermer l'enregistreur.")
    try:
        while True:
            raccourci = attendre_touche()
            if raccourci == FILMER:
                try:
                    raccourci = filmer(ffmpeg, args.recherche, a_publier)
                except Exception:      # un échec ne doit pas fermer l'enregistreur
                    dire("Erreur inattendue :\n" + traceback.format_exc())
                    bip_echec()
            if raccourci == FERMER:
                dire("Fermé.")
                return
    finally:
        a_publier.put(None)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Fermé.")
