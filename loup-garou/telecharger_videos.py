#!/usr/bin/env python3
"""Retélécharge en HD les vidéos floues du vidéoprojecteur.

Pour chaque vidéo du dossier videos/ (sauf celles de la TV, en _1) dont l'image fait moins de
1080 pixels de haut, le script retrouve LA MÊME vidéo sur Pixabay (le Mac retient l'adresse d'où
chaque fichier a été téléchargé, même après l'avoir renommé) et la retélécharge en 1920 × 1080
ou plus, sous le même nom. L'ancienne est rangée dans videos_originaux/avant_hd/ (rien n'est perdu).
Si l'origine d'une vidéo est inconnue, elle est laissée telle quelle (ou, avec --theme, remplacée
par une autre vidéo sur fond noir du même thème).

Il faut une clé gratuite Pixabay : crée un compte sur pixabay.com, puis va sur
https://pixabay.com/api/docs/ : ta clé est affichée dans la section « Parameters » (key).
Mets-la dans un fichier pixabay_cle.txt à côté de ce script (il n'est jamais publié).

Utilisation (sur le Mac, dans le dossier loup-garou) :
    python3 telecharger_videos.py --apercu    # montre ce qui serait téléchargé, sans rien changer
    python3 telecharger_videos.py             # remplace les vidéos de moins de 1080 pixels
    python3 telecharger_videos.py --tout      # retélécharge toutes les vidéos du projecteur
    python3 telecharger_videos.py --theme     # origine inconnue : prendre une vidéo du même thème
    python3 telecharger_videos.py --creer chasseur   # crée les vidéos plafond + murs d'un bouton qui n'en a pas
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
    "victoire_solitaire": "lightning", "chasseur": "crosshair target", "chien_loup": "wolf",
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


def origine(*chemins):
    """Numéro Pixabay de la vidéo, lu dans « Provenance » du fichier (adresse de téléchargement)."""
    for chemin in chemins:
        if not chemin or not os.path.exists(chemin):
            continue
        try:
            r = subprocess.run(["mdls", "-raw", "-name", "kMDItemWhereFroms", chemin], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        for motif in (r"pixabay\.com/video/\d{4}/\d{2}/\d{2}/(\d+)-",            # fichier récent
                      r"pixabay\.com/vimeo/\d+/[^\s\"?]*?-(\d+)\.mp4",           # fichier ancien
                      r"pixabay\.com/(?:[a-z]{2}/)?videos/(?:[^\s\"/]*-)?(\d+)/"):  # page de la vidéo
            m = re.search(motif, r.stdout)
            if m:
                return m.group(1)
    return None


def demander(cle, params):
    url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(dict(params, key=cle))
    for essai in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30, context=CONTEXTE_SSL) as r:
                return json.load(r).get("hits", [])
        except urllib.error.HTTPError as e:
            if e.code in (401, 403) or (e.code == 400 and "id" not in params):
                sys.exit("❌ Clé Pixabay refusée : vérifie le contenu de pixabay_cle.txt.")
            if e.code == 400:
                return []  # vidéo retirée de Pixabay
            if e.code == 429:
                time.sleep(20 * (essai + 1))
                continue
            raise
    return []


def versions_hd(hits):
    """Pour chaque résultat, sa version en 1080 ou plus (de préférence 1920×1080, légère et nette)."""
    choix = []
    for h in hits:
        tailles = [v for v in (h.get("videos") or {}).values() if v.get("url") and (v.get("height") or 0) >= 1080]
        if tailles:
            meilleure = min(tailles, key=lambda v: v["height"])
            choix.append({"url": meilleure["url"], "hauteur": meilleure["height"], "largeur": meilleure["width"],
                          "tags": h.get("tags", ""), "page": h.get("pageURL", "")})
    return choix


def decouper(nom):
    """« attaque_mur gauche.mp4 » -> ("attaque", "mur_gauche")."""
    base = os.path.splitext(nom)[0].lower().replace(" ", "_").replace("-", "_")
    for zone in ("mur_gauche", "mur_droit", "plafond", "2", "1"):
        if base.endswith("_" + zone):
            return base[: -len(zone) - 1], zone
    return base, None


def chercher(cle, requete, cache={}):
    if requete not in cache:
        cache[requete] = versions_hd(demander(cle, {"q": requete + " black background", "per_page": 50,
                                                    "safesearch": "true"}))
        time.sleep(1)  # on reste poli avec Pixabay
    return cache[requete]


def telecharger(url, destination):
    temp = destination + ".partiel"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120, context=CONTEXTE_SSL) as r, \
            open(temp, "wb") as f:
        shutil.copyfileobj(r, f, 1024 * 256)
    os.replace(temp, destination)


def main():
    apercu, tout, theme = "--apercu" in sys.argv, "--tout" in sys.argv, "--theme" in sys.argv
    cle = cle_pixabay()
    if not cle:
        sys.exit("❌ Pas de clé Pixabay. Crée pixabay_cle.txt (voir l'explication en haut de ce fichier).")
    if not os.path.isdir(VIDEOS):
        sys.exit("❌ Dossier videos introuvable.")
    if "--creer" in sys.argv:
        return creer(cle, sys.argv[sys.argv.index("--creer") + 1:], apercu)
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
        # 1) la même vidéo, retrouvée grâce à l'adresse de téléchargement mémorisée par le Mac
        numero = origine(chemin, os.path.join(ICI, "videos_originaux", nom), os.path.join(SAUVEGARDE, nom))
        c, quoi = None, ""
        if numero:
            hd = versions_hd(demander(cle, {"id": numero}))
            time.sleep(1)
            if hd:
                c, quoi = hd[0], "même vidéo"
            else:
                print(f"⚠️  {nom} : la vidéo n°{numero} n'existe pas en HD sur Pixabay", end="")
        # 2) sinon, seulement si on l'a demandé : une autre vidéo du même thème
        if not c and theme:
            requete = RECHERCHES.get(base) or base.replace("_", " ")
            choix = chercher(cle, requete)
            if choix:
                c, quoi = choix[RANG_ZONE.get(zone, 0) % len(choix)], f"autre vidéo « {requete} »"
        if not c:
            if not numero:
                print(f"⚠️  {nom} : origine inconnue", end="")
            print(" -> gardée telle quelle" + ("" if theme else " (ajoute --theme pour la remplacer par une vidéo du même thème)"))
            ignores += 1
            continue
        print(f"{'🔎' if apercu else '⬇️ '} {nom} ({h or '?'} px) -> {c['largeur']}×{c['hauteur']}, {quoi}")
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
        print(f"   {ignores} vidéo(s) laissée(s) telle(s) quelle(s).")


def creer(cle, noms, apercu):
    """Crée <nom>_plafond, <nom>_mur_gauche et <nom>_mur_droit (vidéos HD du thème) s'ils n'existent pas."""
    noms = [n for n in noms if not n.startswith("--")]
    if not noms:
        sys.exit("Indique le nom du bouton, par exemple : python3 telecharger_videos.py --creer chasseur")
    existants = {decouper(f) for f in os.listdir(VIDEOS)}
    for nom in noms:
        nom = nom.lower()
        requete = RECHERCHES.get(nom) or nom.replace("_", " ")
        choix = chercher(cle, requete)
        if not choix:
            print(f"⚠️  aucune vidéo HD trouvée pour « {requete} »")
            continue
        for zone in ("plafond", "mur_gauche", "mur_droit"):
            if (nom, zone) in existants:
                print(f"   {nom}_{zone} existe déjà, gardée")
                continue
            c = choix[RANG_ZONE[zone] % len(choix)]
            print(f"{'🔎' if apercu else '⬇️ '} {nom}_{zone}.mp4 -> {c['largeur']}×{c['hauteur']} « {c['tags']} »")
            if not apercu:
                try:
                    telecharger(c["url"], os.path.join(VIDEOS, f"{nom}_{zone}.mp4"))
                except Exception as e:  # noqa: BLE001
                    print(f"   ! échec ({e})")
    print("\nAperçu seulement : relance sans --apercu pour télécharger." if apercu
          else "\n✅ Terminé. Recharge la page /mapping.")


if __name__ == "__main__":
    main()
