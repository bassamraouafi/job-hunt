"""Où chercher les offres. Chaque source renvoie des offres au même format."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from . import stockage
from .filtres import LANGUES, ZONES, deviner_contrat, simplifier

JETON = "https://entreprise.francetravail.fr/connexion/oauth2/access_token?realm=%2Fpartenaire"
API = "https://api.francetravail.io/partenaire/offresdemploi/v2"
TYPES = {"CDI": "CDI", "CDD": "CDD", "Intérim": "MIS", "Freelance": "LIB,FRA"}
RAYON = 20  # km autour d'une ville choisie
CODES = {"CDI": "CDI", "CDD": "CDD", "MIS": "Intérim", "SAI": "CDD", "LIB": "Freelance", "FRA": "Freelance", "DIN": "CDI intérimaire"}


class Panne(Exception):
    """Une source n'a pas répondu ; le message est affiché tel quel."""


def _http(requete):
    for essai in range(3):
        try:
            with urllib.request.urlopen(requete, timeout=30) as r:
                corps = r.read()
                return json.loads(corps) if corps else {}
        except urllib.error.HTTPError as e:
            if e.code == 429 and essai < 2:
                time.sleep(min(10, int(e.headers.get("Retry-After") or 2)))
                continue
            if e.code in (400, 401, 403) and "access_token" in requete.full_url:
                raise Panne("identifiants refusés : vérifie-les dans les réglages") from None
            raise Panne(f"erreur {e.code}") from None
        except (urllib.error.URLError, TimeoutError):
            raise Panne("site injoignable, vérifie ta connexion") from None


def _france_travail_offre(r):
    lieu, ent = r.get("lieuTravail") or {}, r.get("entreprise") or {}
    alternance = r.get("alternance")
    return {"source": "France Travail", "ref": r.get("id"), "titre": r.get("intitule") or "", "entreprise": ent.get("nom") or "",
            "lieu": lieu.get("libelle") or "", "contrat": "Alternance" if alternance else CODES.get(r.get("typeContrat"), r.get("typeContrat") or ""),
            "salaire": (r.get("salaire") or {}).get("libelle") or "", "experience": r.get("experienceLibelle") or "",
            "date": (r.get("dateCreation") or "")[:10],
            "langues": [c for c, (nom, _) in LANGUES.items() for l in r.get("langues") or [] if l.get("exigence") == "E" and simplifier(l.get("libelle")) == simplifier(nom)],
            "description": r.get("description") or "",
            "url": (r.get("origineOffre") or {}).get("urlOrigine") or f"https://candidat.francetravail.fr/offres/recherche/detail/{r.get('id')}"}


def france_travail(profil, jours):
    acces = stockage.cles()
    if not acces["id"] or not acces["secret"]:
        raise Panne("identifiants manquants : ajoute-les dans les réglages")
    corps = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": acces["id"], "client_secret": acces["secret"],
                                    "scope": "api_offresdemploiv2 o2dsoffre"}).encode()
    jeton = _http(urllib.request.Request(JETON, corps, {"Content-Type": "application/x-www-form-urlencoded"})).get("access_token")
    if not jeton:
        raise Panne("pas de jeton d'accès reçu")
    entetes = {"Authorization": f"Bearer {jeton}", "Accept": "application/json"}
    zone, lieux = profil["zone"], [{}]
    if zone == "autre":
        lieux = [{"commune": _commune(profil["ville"], entetes), "distance": RAYON}]
    elif ZONES[zone]:  # l'API accepte cinq départements à la fois
        lieux = [{"departement": ",".join(ZONES[zone][i:i + 5])} for i in range(0, len(ZONES[zone]), 5)]
    contrats, sorties = profil["contrats"], []
    for metier in profil["metiers"]:
        for lieu in lieux:
            q = {"motsCles": metier, "range": "0-149", "publieeDepuis": next((j for j in (1, 3, 7, 14, 31) if j >= jours), 31), **lieu}
            if contrats and all(c in TYPES for c in contrats):
                q["typeContrat"] = ",".join(TYPES[c] for c in contrats)
            rep = _http(urllib.request.Request(f"{API}/offres/search?{urllib.parse.urlencode(q)}", headers=entetes))
            sorties += [_france_travail_offre(r) for r in rep.get("resultats") or []]
            time.sleep(.2)
    if zone == "autre":
        sorties = [{**o, "autour": profil["ville"]} for o in sorties]
    return sorties


def _commune(ville, entetes):
    if not ville.strip():
        raise Panne("indique une ville dans les réglages")
    cherche = re.sub(r"[^a-z0-9]+", " ", simplifier(ville)).strip()
    for c in _http(urllib.request.Request(f"{API}/referentiel/communes", headers=entetes)) or []:
        if re.sub(r"[^a-z0-9]+", " ", simplifier(c.get("libelle"))).strip() == cherche:
            return c["code"]
    raise Panne(f"ville introuvable : {ville}")


def _texte(v):
    return "" if v is None or v != v else str(v)


RYTHMES = {"yearly": "Annuel de", "monthly": "Mensuel de", "daily": "Par jour, de", "hourly": "Horaire de"}


def _site(nom_site, affiche):
    def chercher(profil, jours):
        try:
            from jobspy import scrape_jobs
        except ImportError:
            raise Panne("module absent : lance « pip install python-jobspy »") from None
        zone, sorties = profil["zone"], []
        if zone == "autre" and not profil["ville"].strip():
            raise Panne("indique une ville dans les réglages")
        ou = {"idf": "Île-de-France, France", "france": "France", "autre": f"{profil['ville']}, France"}.get(zone, "Paris, France")
        for metier in profil["metiers"]:
            try:
                table = scrape_jobs(site_name=[nom_site], search_term=metier, location=ou, country_indeed="france",
                                    results_wanted=40, hours_old=jours * 24, linkedin_fetch_description=nom_site == "linkedin", verbose=0)
            except Exception as e:
                raise Panne(f"recherche bloquée ({type(e).__name__})") from None
            for r in table.to_dict("records"):
                titre, texte = _texte(r.get("title")), re.sub(r"\\([^\w\s])", r"\1", _texte(r.get("description")))
                bas, haut = _texte(r.get("min_amount")), _texte(r.get("max_amount"))
                sorties.append({"source": affiche, "ref": _texte(r.get("id")), "titre": titre, "entreprise": _texte(r.get("company")),
                                "lieu": _texte(r.get("location")), "contrat": deviner_contrat(titre, texte), "date": _texte(r.get("date_posted"))[:10],
                                "salaire": f"{RYTHMES.get(_texte(r.get('interval')), '')} {float(bas):.0f} à {float(haut):.0f} {_texte(r.get('currency'))}".strip() if bas and haut else "",
                                "distance": r.get("is_remote") is True, "autour": profil["ville"] if zone == "autre" else "",
                                "experience": "", "description": texte, "url": _texte(r.get("job_url_direct")) or _texte(r.get("job_url"))})
            time.sleep(2)
        return sorties
    return chercher


SOURCES = {"france_travail": ("France Travail", france_travail), "indeed": ("Indeed", _site("indeed", "Indeed")),
           "linkedin": ("LinkedIn", _site("linkedin", "LinkedIn"))}


def chercher(jours=None, sources=None):
    p = stockage.profil()
    jours = jours or p["jours"]
    if not p["metiers"]:
        raise ValueError("Ajoute d'abord au moins un métier dans ton profil")
    bilan, trouvees = {}, []
    for cle in p["sources"]:
        if cle not in (sources or SOURCES):
            continue
        nom, fonction = (sources or SOURCES)[cle]
        try:
            lot = fonction(p, jours)
            trouvees += lot
            bilan[nom] = len(lot)
        except Panne as e:
            bilan[nom] = str(e)
    if not bilan:
        raise ValueError("Active au moins une source dans les réglages")
    nouvelles = stockage.ajouter(trouvees)
    return stockage.info("recherche", {"quand": datetime.now().isoformat(timespec="minutes"), "sources": bilan, "trouvees": len(trouvees), "nouvelles": nouvelles})
