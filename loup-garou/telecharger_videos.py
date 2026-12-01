#!/usr/bin/env python3
"""Remplace automatiquement les vidéos floues du vidéoprojecteur par des vidéos HD de Pixabay.

Pour chaque vidéo du dossier videos/ (sauf celles de la TV, en _1) dont l'image fait moins de
1080 pixels de haut, le script cherche sur Pixabay une vidéo sur fond noir du même thème, en
1920 × 1080 au minimum, et la télécharge sous le même nom. L'ancienne est rangée dans
videos_originaux/avant_hd/ (rien n'est perdu).

Il faut une clé gratuite Pixabay : crée un compte sur pixabay.com, puis va sur
https://pixabay.com/api/docs/ : ta clé est affichée dans la section « Parameters » (key).
Mets-la dans un fichier pixabay_cle.txt à côté de ce script (il n'est jamais publié).

Utilisation (sur le Mac, dans le dossier loup-garou) :
    python3 telecharger_videos.py --apercu    # montre ce qui serait téléchargé, sans rien changer
    python3 telecharger_videos.py             # remplace les vidéos de moins de 1080 pixels
    python3 telecharger_videos.py --tout      # remplace toutes les vidéos du projecteur
"""
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# Le Python de python.org sur Mac n'a pas de certificats : on prend ceux de « certifi »
try:
    import certifi
    CONTEXTE_SSL = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CONTEXTE_SSL = ssl.create_default_context()

ICI = os.path.dirname(os.path.abspath(__file__))
VIDEOS = os.path.join(ICI, "videos")
SAUVEGARDE = os.path.join(ICI, "videos_originaux", "avant_hd")
UA = {"User-Agent": "PadLoupGarou/1.0 (usage personnel) python-urllib"}

# Recherche Pixabay pour chaque nom de vidéo (thème ou bouton)
RECHERCHES = {
    "nuit": "moon night sky", "foret": "red eyes dark", "attaque": "claw scratch", "petite_fille": "candle flame",
    "cristal": "magic orb purple", "chaudron": "magic smoke green", "coeurs": "hearts", "amoureux_decouvre": "pink particles",
    "orbes": "bokeh lights", "spirale": "hypnotic spiral", "ensorceles": "purple magic smoke", "feuilles": "falling leaves",
    "renard": "orange smoke", "ours": "paw print", "chevalier": "sparks", "ange": "angel wings light",
    "victoire_ange": "angel wings light", "defaut": "dust particles", "medaille": "gold particles",
    "maire_elu": "golden confetti", "fete_medieval": "fire sparks embers", "braises": "embers", "debat": "smoke",
    "horloge": "clock", "aube": "sun rays light leaks", "sang": "blood drops", "flammes": "fire flames",
    "suspense": "dark smoke", "victoire_village": "fireworks", "victoire_loup": "red smoke", "victoire_loups": "red smoke",
    "victoire_solitaire": "lightning", "chasseur": "crosshair", "chien_loup": "wolf",
}
# une vidéo différente par surface : le plafond prend le 1er résultat, les murs les suivants
RANG_ZONE = {"2": 0, "plafond": 0, "mur_gauche": 1, "mur_droit": 2}
EXT = (".mp4", ".mov", ".m4v", ".webm")
# vidéos à ne jamais remplacer (celles que tu as choisies et qui te plaisent), sans extension
GARDER = {"chaudron_2"}


def cle_pixabay():
    for i, a in enumerate(sys.argv):
        if a == "--cle" and i + 1 < len(sys.argv):
            return sys.argv[i + 1].strip()
    chemin = os.path.join(ICI, "pixabay_cle.txt")
    if os.path.exists(chemin):
        return open(chemin, encoding="utf-8").read().strip()
    return os.environ.get("PIXABAY_KEY", "").strip()


def hauteur(chemin):
    """Hauteur de l'image en pixels (outil mdls du Mac). None si inconnue."""
    try:
        r = subprocess.run(["mdls", "-raw", "-name", "kMDItemPixelHeight", chemin], capture_output=True, text=True, timeout=10)
        return int(r.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def decouper(nom):
    """« attaque_mur gauche.mp4 » -> ("attaque", "mur_gauche")."""
    base = os.path.splitext(nom)[0].lower().replace(" ", "_").replace("-", "_")
    for zone in ("mur_gauche", "mur_droit", "plafond", "2", "1"):
        if base.endswith("_" + zone):
            return base[: -len(zone) - 1], zone
    return base, None


def chercher(cle, requete, cache={}):
    if requete in cache:
        return cache[requete]
    url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
        {"key": cle, "q": requete + " black background", "per_page": 50, "safesearch": "true"})
    for essai in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30, context=CONTEXTE_SSL) as r:
                hits = json.load(r).get("hits", [])
            break
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403):
                sys.exit("❌ Clé Pixabay refusée : vérifie le contenu de pixabay_cle.txt.")
            if e.code == 429:
                time.sleep(20 * (essai + 1))
                continue
            raise
    else:
        hits = []
    # on garde les vidéos en 1080 ou plus ; de préférence la version 1920×1080 (légère et nette)
    choix = []
    for h in hits:
        tailles = [v for v in (h.get("videos") or {}).values() if v.get("url") and (v.get("height") or 0) >= 1080]
        if tailles:
            meilleure = min(tailles, key=lambda v: v["height"])
            choix.append({"url": meilleure["url"], "hauteur": meilleure["height"], "largeur": meilleure["width"],
                          "tags": h.get("tags", ""), "page": h.get("pageURL", "")})
    cache[requete] = choix
    time.sleep(1)  # on reste poli avec Pixabay
    return choix


def telecharger(url, destination):
    temp = destination + ".partiel"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120, context=CONTEXTE_SSL) as r, \
            open(temp, "wb") as f:
        shutil.copyfileobj(r, f, 1024 * 256)
    os.replace(temp, destination)


def main():
    apercu, tout = "--apercu" in sys.argv, "--tout" in sys.argv
    cle = cle_pixabay()
    if not cle:
        sys.exit("❌ Pas de clé Pixabay. Crée pixabay_cle.txt (voir l'explication en haut de ce fichier).")
    if not os.path.isdir(VIDEOS):
        sys.exit("❌ Dossier videos introuvable.")
    fichiers = sorted(f for f in os.listdir(VIDEOS) if f.lower().endswith(EXT))
    faits = ignores = 0
    for nom in fichiers:
        base, zone = decouper(nom)
        if zone == "1" or zone is None:
            continue  # vidéos de la TV : on n'y touche pas
        if os.path.splitext(nom)[0].lower().replace(" ", "_") in GARDER:
            continue
        chemin = os.path.join(VIDEOS, nom)
        h = hauteur(chemin)
        if not tout and h is not None and h >= 1080:
            continue
        requete = RECHERCHES.get(base) or base.replace("_", " ")
        choix = chercher(cle, requete)
        rang = RANG_ZONE.get(zone, 0)
        if not choix:
            print(f"⚠️  {nom} : aucune vidéo HD trouvée pour « {requete} », gardée telle quelle")
            ignores += 1
            continue
        c = choix[rang % len(choix)]
        print(f"{'🔎' if apercu else '⬇️ '} {nom} ({h or '?'} px) -> {c['largeur']}×{c['hauteur']} « {c['tags']} »")
        if apercu:
            continue
        os.makedirs(SAUVEGARDE, exist_ok=True)
        if not os.path.exists(os.path.join(SAUVEGARDE, nom)):
            shutil.copy2(chemin, os.path.join(SAUVEGARDE, nom))
        # même nom, en .mp4 (format des vidéos Pixabay)
        destination = os.path.join(VIDEOS, os.path.splitext(nom)[0] + ".mp4")
        try:
            telecharger(c["url"], destination)
        except Exception as e:  # noqa: BLE001 - on continue avec les autres
            print(f"   ! échec ({e}), ancienne vidéo gardée")
            continue
        if destination != chemin and os.path.exists(chemin):
            os.remove(chemin)
        faits += 1
    if apercu:
        print("\nAperçu seulement : relance sans --apercu pour télécharger.")
    else:
        print(f"\n✅ {faits} vidéo(s) remplacée(s) en HD. Anciennes versions : videos_originaux/avant_hd/")
        print("   Recharge la page /mapping pour voir les nouvelles vidéos.")
    if ignores:
        print(f"   {ignores} vidéo(s) sans équivalent HD trouvé.")


if __name__ == "__main__":
    main()
