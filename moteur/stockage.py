"""Données locales : une base SQLite pour les offres, deux fichiers JSON pour le profil et les clés."""
import hashlib
import json
import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from .filtres import CONTRATS, LANGUES, ZONES, nom_entreprise, raisons, simplifier, teletravail
from .notation import noter

STATUTS = ("nouvelle", "gardee", "postulee", "entretien", "acceptee", "refusee", "ignoree")
PERSONNE = {"cv": "", "metiers": [], "competences": [], "annees": 0}
REGLAGES = {"zone": "paris", "ville": "", "teletravail": "peu_importe", "contrats": ["CDI"], "employeur": "direct", "entreprises_bloquees": "",
            "entreprises_ok": "", "langues": ["francais"], "autre_langue": "ecarter", "salaire_min": 0, "annees_max": 0,
            "mots_exclus": ["stage", "alternance"], "mots_requis": [], "jours": 14, "sources": ["france_travail"]}
PROFIL = {**PERSONNE, **REGLAGES}
CHOIX = {"zone": tuple(ZONES), "teletravail": ("peu_importe", "possible", "complet"), "contrats": tuple(CONTRATS), "employeur": ("direct", "tous", "esn"),
         "langues": tuple(LANGUES), "autre_langue": ("ecarter", "baisser"), "jours": (1, 7, 14, 31), "sources": ("france_travail", "indeed", "linkedin")}
MAXIMUM = {"salaire_min": 500}
VERROU = threading.RLock()


def dossier():
    d = Path(os.environ.get("JOBRADAR_DOSSIER") or Path.home() / ".jobradar")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _lire(nom, defaut):
    f = dossier() / nom
    return {**defaut, **json.loads(f.read_text(encoding="utf-8"))} if f.exists() else dict(defaut)


def _ecrire(nom, valeur, secret=False):
    f = dossier() / nom
    prov = f.with_suffix(".tmp")
    prov.write_text(json.dumps(valeur, ensure_ascii=False, indent=2), encoding="utf-8")
    if secret:
        os.chmod(prov, 0o600)
    prov.replace(f)


def profil():
    p = _lire("profil.json", PROFIL)
    return {k: p[k] for k in PROFIL}


def enregistrer_profil(changements):
    with VERROU:
        p = profil()
        for cle, valeur in changements.items():
            if cle not in PROFIL:
                raise ValueError(f"Champ inconnu : {cle}")
            attendu = type(PROFIL[cle])
            if attendu is int:
                valeur = max(0, min(MAXIMUM.get(cle, 60), int(valeur or 0)))
            elif attendu is list:
                if not isinstance(valeur, list):
                    raise ValueError(f"{cle} doit être une liste")
                valeur = list(dict.fromkeys(str(v).strip() for v in valeur if str(v).strip()))
            elif not isinstance(valeur, attendu):
                raise ValueError(f"Valeur incorrecte pour {cle}")
            if cle in CHOIX and any(v not in CHOIX[cle] for v in (valeur if attendu is list else [valeur])):
                raise ValueError(f"{cle} : choix possibles {', '.join(map(str, CHOIX[cle]))}")
            p[cle] = valeur
        _ecrire("profil.json", p)
        return p


def cles():
    return _lire("cles.json", {"id": "", "secret": ""})


def enregistrer_cles(identifiant, secret):
    _ecrire("cles.json", {"id": identifiant.strip(), "secret": secret.strip()}, secret=True)


def _base():
    b = sqlite3.connect(dossier() / "offres.db", timeout=10)
    b.row_factory = sqlite3.Row
    b.executescript("""create table if not exists offres(id text primary key, empreinte text, donnees text not null,
        statut text not null default 'nouvelle', forcee integer not null default 0, memo text not null default '',
        entretien text not null default '', vue text not null, change text not null);
        create index if not exists par_empreinte on offres(empreinte);
        create table if not exists textes(offre text, genre text, contenu text not null, change text not null, primary key(offre, genre));
        create table if not exists infos(cle text primary key, valeur text not null);""")
    return b


def empreinte(offre):
    """Deux annonces du même poste donnent la même empreinte, quel que soit le site."""
    nom = nom_entreprise(offre.get("entreprise"))
    if not nom:
        return ""
    titre = re.sub(r"\(?\b[hfx]\s*/\s*[hfx](?:\s*/\s*[hfx])?\b\)?", " ", simplifier(offre.get("titre")))
    lieu = re.search(r"\b\d{2}\b|[a-z]{3,}", simplifier(offre.get("lieu")))
    lieu = re.sub(r"^75$", "paris", lieu.group(0)) if lieu else ""
    return "|".join((nom, " ".join(sorted(set(re.findall(r"[a-z0-9+#]+", titre)))), lieu))


def ajouter(offres):
    """Ajoute les offres inconnues. Une offre déjà vue garde son statut et ses notes."""
    maintenant, ajoutees = datetime.now().isoformat(timespec="seconds"), 0
    with closing(_base()) as b, b:
        for o in offres:
            if not o.get("titre"):
                continue
            ident = hashlib.sha256(f"{o.get('source')}|{o.get('ref') or o.get('url') or o['titre'] + str(o.get('entreprise'))}".encode()).hexdigest()[:10]
            marque = empreinte(o)
            if b.execute("select 1 from offres where id=? or (empreinte=? and empreinte<>'')", (ident, marque)).fetchone():
                continue
            b.execute("insert into offres(id,empreinte,donnees,vue,change) values(?,?,?,?,?)",
                      (ident, marque, json.dumps(o, ensure_ascii=False), maintenant, maintenant))
            ajoutees += 1
    return ajoutees


def _complete(ligne, p, textes):
    o = json.loads(ligne["donnees"])
    motifs = [] if ligne["forcee"] else raisons(o, p)
    return {**o, "id": ligne["id"], "statut": ligne["statut"], "memo": ligne["memo"], "entretien": ligne["entretien"], "vue": ligne["vue"],
            "ecartee": motifs, "teletravail": teletravail(o), **noter(o, p), "textes": textes}


def offres():
    p = profil()
    with closing(_base()) as b:
        textes = {}
        for t in b.execute("select * from textes"):
            textes.setdefault(t["offre"], {})[t["genre"]] = t["contenu"]
        tout = [_complete(l, p, textes.get(l["id"], {})) for l in b.execute("select * from offres")]
    return sorted(tout, key=lambda o: (-o["note"], str(o.get("date") or "")))


def offre(ident):
    trouvee = next((o for o in offres() if o["id"] == ident), None)
    if not trouvee:
        raise ValueError("Offre introuvable")
    return trouvee


def modifier(ident, **champs):
    if "statut" in champs and champs["statut"] not in STATUTS:
        raise ValueError(f"Statut inconnu. Choix : {', '.join(STATUTS)}")
    if champs.get("entretien"):
        datetime.fromisoformat(champs["entretien"])
    permis = {k: v for k, v in champs.items() if k in ("statut", "memo", "entretien", "forcee")}
    permis["change"] = datetime.now().isoformat(timespec="seconds")
    with closing(_base()) as b, b:
        n = b.execute(f"update offres set {', '.join(k + '=?' for k in permis)} where id=?", (*permis.values(), ident)).rowcount
    if not n:
        raise ValueError("Offre introuvable")


def enregistrer_texte(ident, genre, contenu):
    offre(ident)
    with closing(_base()) as b, b:
        b.execute("insert or replace into textes values(?,?,?,?)", (ident, genre, contenu, datetime.now().isoformat(timespec="seconds")))


def info(cle, valeur=None):
    with closing(_base()) as b, b:
        if valeur is not None:
            b.execute("insert or replace into infos values(?,?)", (cle, json.dumps(valeur, ensure_ascii=False)))
            return valeur
        ligne = b.execute("select valeur from infos where cle=?", (cle,)).fetchone()
        return json.loads(ligne["valeur"]) if ligne else None


def aujourd_hui():
    return date.today().isoformat()
