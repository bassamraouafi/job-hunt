"""Note de 0 à 100 : métier (35), compétences (45), expérience (20), moins 15 si une langue manque."""
import re

from .filtres import alertes, annees, contient, langues_en_trop, simplifier

VIDES = {"de", "du", "des", "la", "le", "les", "et", "en", "ou", "h", "f", "hf", "ingenieur", "ingenieure", "developpeur", "developpeuse"}


def _metier(titre, metiers):
    mots = set(re.findall(r"[a-z0-9+#]+", simplifier(titre)))
    mieux = 0.0
    for metier in metiers:
        tous = set(re.findall(r"[a-z0-9+#]+", simplifier(metier)))
        utiles = (tous - VIDES) or tous
        if utiles:
            mieux = max(mieux, len(utiles & mots) / len(utiles))
    return mieux


def noter(offre, profil):
    texte = simplifier(f"{offre.get('titre')} {offre.get('description')}")
    competences = [c for c in profil.get("competences") or [] if c.strip()]
    trouvees = [c for c in competences if contient(c, texte)]
    metier = _metier(offre.get("titre"), profil.get("metiers") or [])
    detail = [{"ok": metier >= .5, "texte": "Le titre correspond à un métier que tu cherches" if metier >= .5 else "Le titre s'éloigne des métiers que tu cherches"}]
    note = 35 * metier
    if competences:
        note += 45 * min(1, len(trouvees) / min(6, len(competences)))
        detail.append({"ok": len(trouvees) >= 3, "texte": f"{len(trouvees)} de tes compétences citées" + (f" : {', '.join(trouvees[:8])}" if trouvees else "")})
    demande, moi = annees(offre), int(profil.get("annees") or 0)
    if demande is None:
        note += 10
    elif demande <= moi + 1:
        note += 20
        detail.append({"ok": True, "texte": f"{demande} an(s) d'expérience demandés, tu en as {moi}"})
    else:
        detail.append({"ok": False, "texte": f"{demande} ans d'expérience demandés, tu en as {moi}"})
    points = alertes(offre, profil)
    if langues_en_trop(offre, profil):
        note -= 15
    detail += [{"ok": False, "texte": p} for p in points]
    return {"note": max(0, min(100, round(note))), "detail": detail, "trouvees": trouvees}
