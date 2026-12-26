import base64
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile

import pytest

from moteur import claude, cv, serveur, sources, stockage
from moteur.filtres import alertes, annees, departement, deviner_contrat, hors_zone, langues_exigees, raisons, salaire_annuel, teletravail
from moteur.notation import noter

P = {**stockage.PROFIL, "metiers": ["Ingénieur DevOps"], "competences": ["Jenkins", "Docker", "Ansible", "C++"], "annees": 5}
CV = "Camille Exemple\ncamille@example.com 06 12 34 56 78\nIngénieur DevOps chez Banque Test, 2021 - 2026\n5 ans d'expérience. Jenkins, Docker, Ansible, Java.\nMaster informatique."


def o(**k):
    return {"source": "Test", "ref": k.get("titre", "x") + k.get("entreprise", ""), "titre": "Ingénieur DevOps", "entreprise": "Banque Test", "lieu": "75 - Paris", "contrat": "CDI", "description": "Jenkins et Docker.", **k}


@pytest.fixture(autouse=True)
def donnees(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBRADAR_DOSSIER", str(tmp_path))


@pytest.mark.parametrize("nom", ["Capgemini", "SOPRA STERIA GROUP", "Alten SA", "CGI France", "Devoteam", "Michael Page"])
def test_esn_et_cabinets_ecartes(nom):
    assert raisons(o(entreprise=nom), P)
    assert not raisons(o(entreprise=nom), {**P, "employeur": "tous"})
    assert not raisons(o(entreprise=nom), {**P, "entreprises_ok": nom})


@pytest.mark.parametrize("nom", ["Banque Test", "Altenberg", "Siigma", "Talandis"])
def test_employeur_final_garde(nom):
    assert raisons(o(entreprise=nom), P) == []


@pytest.mark.parametrize("texte", ["Vous interviendrez chez notre client, une banque.", "Nous sommes une ESN de 200 personnes.", "Pour l’un de nos clients grands comptes", "Mission en régie à Paris."])
def test_phrases_esn(texte):
    assert raisons(o(description=texte), P)


@pytest.mark.parametrize("texte", ["Nous ne sommes pas une ESN.", "ESN s'abstenir.", "Vous améliorez le service rendu à nos clients.", "Relation avec notre client interne."])
def test_phrases_sans_danger(texte):
    assert raisons(o(description=texte), P) == []


def test_contrat():
    assert raisons(o(contrat="CDD"), P) == ["Contrat : CDD"]
    assert raisons(o(contrat=""), P) == [] and "Contrat non précisé" in alertes(o(contrat=""), P)
    assert deviner_contrat("Stage DevOps", "CDI possible après") == "Stage"
    assert deviner_contrat("DevOps", "Poste en CDI, encadrement d'un stagiaire") == "CDI"
    assert deviner_contrat("DevOps", "Une belle équipe") == ""


def test_mot_interdit_mot_entier():
    assert raisons(o(titre="Stage DevOps"), P) and not raisons(o(titre="DevOps Backstage"), P)


@pytest.mark.parametrize("texte,n", [("5 ans d'expérience minimum", 5), ("Expérience de 3 ans", 3), ("3 à 5 ans d'expérience", 3), ("Entreprise créée il y a 20 ans.", None), ("Rien", None)])
def test_annees(texte, n):
    assert annees(o(description=texte)) == n


def test_annees_champ_officiel():
    assert annees(o(experience="4 An(s)", description="")) == 4


@pytest.mark.parametrize("lieu,zone,attendu", [("75 - PARIS 08", "paris", False), ("92 - Nanterre", "paris", True), ("Boulogne Billancourt, IDF, FR", "petite", False), ("78 - Versailles", "petite", True),
                                               ("78 - Versailles", "idf", False), ("Lyon, FR", "idf", True), ("Lyon, FR", "france", False), ("Île-de-France", "paris", None), ("", "paris", None)])
def test_zone(lieu, zone, attendu):
    assert hors_zone(o(lieu=lieu), {"zone": zone}) is attendu


def test_autre_ville():
    p = {"zone": "autre", "ville": "Lyon"}
    assert hors_zone(o(lieu="69 - LYON 03"), p) is False and hors_zone(o(lieu="75 - Paris"), p) is True
    assert hors_zone(o(lieu="69 - Villeurbanne", autour="Lyon"), p) is False
    assert departement("La Défense") == "92"


def test_choix_employeur():
    esn, direct = o(entreprise="Alten"), o()
    assert raisons(direct, {**P, "employeur": "esn"}) and not raisons(esn, {**P, "employeur": "esn"})
    assert "ESN ou société de conseil connue" in alertes(esn, {**P, "employeur": "tous"})


def test_contrats_au_choix():
    assert not raisons(o(contrat="CDD"), {**P, "contrats": ["CDI", "CDD"]}) and not raisons(o(contrat="CDD"), {**P, "contrats": []})
    assert raisons(o(contrat="CDI"), {**P, "contrats": ["Freelance"]})


@pytest.mark.parametrize("texte,attendu", [("Anglais courant exigé", ["anglais"]), ("Anglais courant serait un plus", []), ("Anglais technique apprécié", []), ("Maîtrise de l’anglais", ["anglais"]), ("Vous parlez couramment anglais", ["anglais"]),
                                           ("Allemand obligatoire", ["allemand"]), ("Bonne communication en français", []), ("Langues obligatoires : aucune", []), ("We are looking for you and your team. " * 10, ["anglais"])])
def test_langues(texte, attendu):
    assert langues_exigees(o(description=texte)) == attendu


def test_regle_langue():
    a = o(description="Jenkins. Anglais courant exigé")
    assert raisons(a, P) == ["Anglais exigé"] and not raisons(a, {**P, "langues": ["francais", "anglais"]}) and not raisons(a, {**P, "autre_langue": "baisser"})


@pytest.mark.parametrize("texte,attendu", [("Annuel de 45000.0 Euros à 55000.0 Euros sur 12.0 mois", 55), ("Mensuel de 3500.0 Euros sur 13.0 mois", 46), ("Horaire de 20 Euros", 36), ("55 à 65 k€ par an", 65), ("Par jour, de 500 à 600 EUR", None), ("Selon profil", None), ("", None)])
def test_salaire(texte, attendu):
    assert salaire_annuel(o(salaire=texte)) == attendu


def test_minimums_et_mots():
    assert raisons(o(salaire="40 k€"), {**P, "salaire_min": 50}) and not raisons(o(), {**P, "salaire_min": 50})
    assert raisons(o(description="10 ans d'expérience"), {**P, "annees_max": 6})
    assert raisons(o(), {**P, "mots_requis": ["Kubernetes"]}) and not raisons(o(), {**P, "mots_requis": ["Kubernetes", "docker"]})


def test_teletravail():
    assert [teletravail(o(description=d)) for d in ("Full remote", "Télétravail 2 jours", "Pas de télétravail", "Sur site")] == ["complet", "possible", "", ""]
    assert raisons(o(description="Télétravail 2 jours"), {**P, "teletravail": "complet"}) and not raisons(o(description="Télétravail 2 jours"), {**P, "teletravail": "possible"})


def test_reglages_verifies():
    for faux in ({"zone": "lune"}, {"langues": ["klingon"]}, {"jours": 3}, {"contrats": "CDI"}):
        with pytest.raises(ValueError):
            stockage.enregistrer_profil(faux)
    stockage.enregistrer_profil({"cv": CV, "zone": "idf", "salaire_min": 9999})
    assert stockage.profil()["salaire_min"] == 500
    stockage.enregistrer_profil(stockage.REGLAGES)
    assert stockage.profil()["zone"] == "paris" and stockage.profil()["cv"] == CV


def test_note():
    bon, loin = noter(o(description="Jenkins, Docker, Ansible, C++. 5 ans d'expérience"), P), noter(o(titre="Comptable", description="Paie"), P)
    assert bon["note"] == 100 and loin["note"] <= 10
    q = {**P, "autre_langue": "baisser"}
    assert noter(o(description="Jenkins. Anglais courant exigé"), q)["note"] == noter(o(description="Jenkins."), P)["note"] - 15
    assert "Java" not in noter(o(description="JavaScript"), {**P, "competences": ["Java"]})["trouvees"]


def test_doublons_et_statut():
    assert stockage.ajouter([o(ref="1"), o(ref="2", titre="Ingénieur DevOps (H/F)", entreprise="Banque Test SAS", lieu="Paris")]) == 1
    ident = stockage.offres()[0]["id"]
    stockage.modifier(ident, statut="postulee", memo="Relancer")
    assert stockage.ajouter([o(ref="3")]) == 0
    assert (stockage.offre(ident)["statut"], stockage.offre(ident)["memo"]) == ("postulee", "Relancer")
    assert stockage.ajouter([o(ref="4", entreprise=""), o(ref="5", entreprise="")]) == 2


def test_filtre_modifiable_apres_coup():
    stockage.ajouter([o(entreprise="Alten")])
    ident = stockage.offres()[0]["id"]
    assert stockage.offre(ident)["ecartee"]
    stockage.modifier(ident, forcee=1)
    assert not stockage.offre(ident)["ecartee"]


def test_france_travail(monkeypatch):
    stockage.enregistrer_profil({**P, "zone": "idf"})
    with pytest.raises(sources.Panne):
        sources.france_travail(stockage.profil(), 7)
    stockage.enregistrer_cles("abc", "def")
    vues = []

    def http(r):
        vues.append(r)
        return {"access_token": "J"} if "access_token" in r.full_url else {"resultats": [{"id": "9", "intitule": "DevOps", "typeContrat": "CDI", "dateCreation": "2026-12-20T10:00:00Z", "entreprise": {"nom": "Banque Test"}, "lieuTravail": {"libelle": "75 - Paris"}}]}
    monkeypatch.setattr(sources, "_http", http)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    r = sources.chercher(10)
    assert len(vues) == 3 and "typeContrat=CDI" in vues[1].full_url and "publieeDepuis=14" in vues[1].full_url
    assert vues[1].headers["Authorization"] == "Bearer J" and (r["trouvees"], r["nouvelles"]) == (2, 1)
    vues.clear()
    stockage.enregistrer_profil({"contrats": ["CDI", "Freelance"], "zone": "france"})
    sources.chercher()
    assert "typeContrat=CDI%2CLIB%2CFRA" in vues[1].full_url and "departement" not in vues[1].full_url


def test_france_travail_autre_ville(monkeypatch):
    stockage.enregistrer_profil({**P, "zone": "autre", "ville": "Saint Étienne", "contrats": ["Stage", "CDI"]})
    stockage.enregistrer_cles("abc", "def")
    vues = []

    def http(r):
        vues.append(r.full_url)
        if "access_token" in r.full_url:
            return {"access_token": "J"}
        return [{"libelle": "SAINT-ETIENNE", "code": "42218"}] if "communes" in r.full_url else {"resultats": [{"id": "1", "intitule": "DevOps", "typeContrat": "CDI", "lieuTravail": {"libelle": "42 - Firminy"}, "langues": [{"libelle": "Anglais", "exigence": "E"}]}]}
    monkeypatch.setattr(sources, "_http", http)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    sources.chercher()
    assert "commune=42218&distance=20" in vues[2] and "typeContrat" not in vues[2]
    assert stockage.offres()[0]["ecartee"] == ["Anglais exigé"]
    stockage.enregistrer_profil({"ville": "Nullepart"})
    assert "introuvable" in sources.chercher()["sources"]["France Travail"]


def test_une_panne_ne_bloque_pas_les_autres():
    stockage.enregistrer_profil({"metiers": ["DevOps"], "sources": ["france_travail", "indeed"]})

    def panne(p, j):
        raise sources.Panne("bloqué")
    r = sources.chercher(7, {"france_travail": ("A", panne), "indeed": ("B", lambda p, j: [o()])})
    assert r["sources"] == {"A": "bloqué", "B": 1} and r["nouvelles"] == 1


def docx(texte):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + "".join(f"<w:p><w:r><w:t>{l}</w:t></w:r></w:p>" for l in texte.split("\n")) + "</w:body></w:document>")
    return f.getvalue()


def test_cv():
    assert cv.lire("cv.docx", docx(CV)) == CV
    vu = cv.reperer(CV)
    assert vu["annees"] == 5 and {"Jenkins", "Docker", "Ansible"} <= set(vu["competences"])
    for nom, contenu in (("cv.exe", b"x" * 200), ("cv.txt", b"court"), ("cv.docx", b"faux" * 50)):
        with pytest.raises(ValueError):
            cv.lire(nom, contenu)


def test_claude():
    stockage.enregistrer_profil({"cv": CV})
    stockage.ajouter([o()])
    ident, recu = stockage.offres()[0]["id"], []
    claude.rediger(ident, "email", lambda m: recu.append(m) or "Objet : Candidature")
    assert "camille@example.com" not in recu[0] and "34 56" not in recu[0] and "Banque Test" in recu[0]
    faux = json.dumps({"nom": "Camille", "titre": "DevOps", "competences": ["Docker", "Terraform"], "experiences": [{"poste": "DevOps", "entreprise": "Google", "dates": "2021 - 2026", "points": ["Gain de 40 %"]}], "formations": [], "langues": []})
    claude.rediger(ident, "cv", lambda m: "```json\n" + faux + "\n```")
    doutes = json.loads(stockage.offre(ident)["textes"]["cv"])["a_verifier"]
    assert doutes[:2] == ["Terraform", "Google"] and doutes[2].startswith("40")
    assert "camille@example.com" in serveur.page_cv(ident)
    with pytest.raises(ValueError):
        claude.rediger(ident, "cv", lambda m: "désolé")


def test_serveur():
    s = serveur.creer(0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_address[1]}"

    def appel(chemin, corps=None, **entetes):
        r = urllib.request.Request(base + chemin, json.dumps(corps).encode() if corps is not None else None, entetes)
        try:
            with urllib.request.urlopen(r) as rep:
                return rep.status, rep.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
    maison = {"X-JobRadar": "1"}
    try:
        assert "JobRadar" in appel("/")[1]
        assert appel("/api/cles", {"id": "a", "secret": "TRES-SECRET"})[0] == 403
        assert appel("/api/etat", Host="pirate.example")[0] == 403
        code, corps = appel("/api/cles", {"id": "a", "secret": "TRES-SECRET"}, **maison)
        assert code == 200 and "TRES-SECRET" not in corps and json.loads(corps)["cles"]
        assert appel("/api/cv", {"nom": "cv.txt", "contenu": base64.b64encode(CV.encode()).decode()}, **maison)[0] == 200
        annonce = {"titre": "DevOps", "description": "Poste en CDI avec Jenkins et Docker, à Paris."}
        assert appel("/api/offre", annonce, **maison)[0] == 200
        assert appel("/api/offre", annonce, **maison)[0] == 400
        ident = stockage.offres()[0]["id"]
        assert appel("/api/modifier", {"id": ident, "statut": "nimporte"}, **maison)[0] == 400
        assert appel("/api/modifier", {"id": ident, "statut": "gardee"}, **maison)[0] == 200
        assert appel("/api/remettre", {}, **maison)[0] == 200
        assert appel("/cv/" + ident)[0] == 404 and appel("/api/profil", {"inconnu": 1}, **maison)[0] == 400
    finally:
        s.shutdown()
