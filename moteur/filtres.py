"""Règles qui écartent une offre : contrat, ESN, intermédiaires, niveau, mots interdits."""
import re
import unicodedata

CONTRATS = {
    "CDI": r"\bcdi\b|duree indeterminee|permanent contract",
    "CDD": r"\bcdd\b|duree determinee|fixed.term",
    "Intérim": r"\binterim\b|\bmission interimaire\b",
    "Stage": r"\bstage\b|\bstagiaire\b|\binternship\b|\bintern\b",
    "Alternance": r"\balternan\w+|\bapprenti\w*|contrat de professionnalisation",
    "Freelance": r"\bfreelance\b|\bindependant\b|\bportage salarial\b|\bprofession liberale\b",
}

# Entreprises de services et cabinets connus. La liste se complète depuis la page Profil.
ESN = """accenture; akkodis; alten; altran; apside; astek; atos; aubay; ausy; avanade; businessdecision; capgemini;
cgi; cognizant; consort; consort group; davidson; davidson consulting; devoteam; econocom; eviden; expleo; extia;
gfi; hardis; helpline; hn services; infosys; infotel; inetum; it link; klanik; meritis; micropole; mc2i; neurones;
neurones it; niji; onepoint; open groupe; proservia; scalian; sii; sogeti; sopra steria; sqli; talan;
tata consultancy services; umanis; viveris; wavestone; wipro; zenika; ntt data; sword; spie ics; modis; ippon""".replace("\n", " ")
INTERMEDIAIRES = """adecco; expectra; experis; externatic; fed it; hays; kelly services; lhh; manpower; michael page;
page personnel; proman; randstad; robert half; robert walters; silkhom; synergie; urban linker; walters people"""

INDICES_ESN = [
    r"\bchez (?:l'un de |un de )?(?:nos|notre) clients?\b",
    r"\bpour (?:le compte de )?(?:l'un de |un de )?(?:nos|notre) clients?\b(?! interne)",
    r"\b(?:l'un|un) de nos clients\b",
    r"\bnos clients grands comptes\b",
    r"\bnotre client\b[^.]{0,40}\brecherche\b",
    r"\ben regie\b", r"\bintercontrat\b", r"\binter-contrat\b",
    r"\bentreprise de services? (?:du )?numerique\b",
    r"\b(?:nous sommes|sommes) une (?:esn|ssii)\b", r"\b(?:esn|ssii) (?:de|specialisee|a taille humaine|independante)\b",
    r"\bcabinet de recrutement\b", r"\bportage salarial\b",
]
LANGUES = {"francais": ("Français", "francais|french"), "anglais": ("Anglais", "anglais|english"), "arabe": ("Arabe", "arabe|arabic"),
           "espagnol": ("Espagnol", "espagnol|spanish"), "allemand": ("Allemand", "allemand|german"), "italien": ("Italien", "italien|italian")}
_NIVEAU = r"(?:courant\w*|couramment|bilingue|exigee?s?|obligatoires?|imperati\w+|indispensable|requise?s?|lu,? ecrit|professionnel(?!le)|operationnel|fluent|required|mandatory|b2|c1|c2)"
_PLUS = r"(?!(?:[^.;\n]{0,40})\b(?:serait un plus|est un plus|un atout|apprecie|souhaite|a plus|nice to have|non requis|pas obligatoire|pas requis))"
ZONES = {"paris": ["75"], "petite": ["75", "92", "93", "94"], "idf": ["75", "77", "78", "91", "92", "93", "94", "95"], "france": [], "autre": []}
VILLES = {"75": "paris", "92": "nanterre|courbevoie|la defense|puteaux|boulogne-billancourt|levallois-perret|issy-les-moulineaux|neuilly-sur-seine|rueil-malmaison|clichy|montrouge|malakoff|colombes|gennevilliers|suresnes|chatillon",
          "93": "saint-denis|montreuil|pantin|bobigny|aubervilliers|saint-ouen|noisy-le-grand|villepinte|tremblay-en-france", "94": "creteil|vincennes|ivry-sur-seine|charenton-le-pont|fontenay-sous-bois|gentilly|arcueil|vitry-sur-seine|villejuif",
          "78": "versailles|saint-quentin-en-yvelines|guyancourt|velizy|poissy|montigny-le-bretonneux", "91": "massy|evry|palaiseau|les ulis|saclay", "95": "cergy|argenteuil|roissy-en-france|sannois|pontoise", "77": "meaux|melun|chessy|marne-la-vallee|lognes"}
FORMES = r"\b(?:sas|sasu|sa|sarl|eurl|sca|scop|se|groupe|group|france|holding)\b"


def simplifier(texte):
    texte = unicodedata.normalize("NFKD", str(texte or "")).replace("’", "'")
    return "".join(c for c in texte if not unicodedata.combining(c)).lower()


def nom_entreprise(nom):
    propre = re.sub(FORMES, " ", re.sub(r"[^a-z0-9]+", " ", simplifier(nom)))
    return " ".join(propre.split())


def _liste(texte):
    return [n for n in (nom_entreprise(x) for x in re.split(r"[;\n,]", texte or "")) if n]


def _dans(nom, liste):
    return next((x for x in liste if nom == x or nom.startswith(x + " ")), None)


def deviner_contrat(titre, texte):
    """Le titre décide d'abord ; dans le texte, un CDI annoncé l'emporte sur les autres mots."""
    for source in (simplifier(titre), simplifier(texte)):
        trouves = [c for c, motif in CONTRATS.items() if re.search(motif, source)]
        if trouves:
            return "CDI" if "CDI" in trouves else trouves[0]
    return ""


def contient(mot, texte):
    return bool(re.search(r"(?<![a-z0-9+#])" + re.escape(simplifier(mot).strip()) + r"(?![a-z0-9+#])", texte))


def annees(offre):
    """Années d'expérience demandées, ou None si l'annonce n'en parle pas."""
    officiel = re.search(r"(\d{1,2})\s*an", simplifier(offre.get("experience")))
    texte = simplifier(offre.get("description"))
    trouve = officiel or re.search(r"(\d{1,2})\s*(?:(?:a|-|/|ou)\s*\d{1,2}\s*)?(?:\+\s*)?an(?:nee)?s?\b(?=[^.\n]{0,30}\b(?:experience|minimum|requis|exige))", texte) \
        or re.search(r"experience[^.\n]{0,30}?(\d{1,2})\s*an", texte)
    n = int(trouve.group(1)) if trouve else 0
    return n if 0 < n <= 20 else None


def departement(lieu):
    lieu = simplifier(lieu)
    code = re.match(r"\s*(\d{2,3}|2[ab])\b", lieu)
    if code:
        return code.group(1)
    return next((d for d, noms in VILLES.items() if re.search(rf"\b(?:{noms})\b", lieu.replace(" ", "-") if "-" in noms and "paris" not in lieu else lieu) or re.search(rf"\b(?:{noms})\b", lieu)), "")


def hors_zone(offre, profil):
    """True : hors zone. None : le lieu est trop vague pour savoir."""
    zone = profil.get("zone", "france")
    lieu = simplifier(offre.get("lieu"))
    if zone == "autre":
        ville = simplifier(profil.get("ville")).strip()
        if not ville or ville in lieu or simplifier(offre.get("autour")).strip() == ville:
            return False
        return True if lieu else None
    if not ZONES.get(zone):
        return False
    code = departement(lieu)
    if code:
        return code not in ZONES[zone]
    if re.search(r"ile-de-france|\bidf\b", lieu):
        return False if zone == "idf" else None
    return None if not lieu or lieu.strip() in ("france", "fr") else True


def teletravail(offre):
    """« complet », « possible », ou vide si l'annonce n'en parle pas ou le refuse."""
    texte = simplifier(f"{offre.get('titre')} {offre.get('lieu')} {offre.get('description')}")
    if re.search(r"\b(?:pas de|sans|aucun) teletravail|teletravail (?:n'est pas|non|impossible)|non eligible au teletravail", texte):
        return ""
    if re.search(r"full.?remote|100 ?% (?:en |de )?(?:teletravail|remote|a distance)|teletravail (?:a )?(?:complet|total|integral|100 ?%)|(?:entierement|totalement) (?:a distance|en teletravail)", texte):
        return "complet"
    return "possible" if offre.get("distance") or re.search(r"\bteletravail|\bremote\b|travail a distance|\bhybride\b", texte) else ""


def langues_exigees(offre):
    texte = simplifier(offre.get("description"))
    trouvees = [c for c in offre.get("langues") or [] if c in LANGUES]
    for cle, (_, noms) in LANGUES.items():
        if re.search(rf"\b(?:{noms})\b[^.;\n]{{0,25}}\b{_NIVEAU}\b{_PLUS}|\b(?:bilingue|maitrise\w*|fluent|courant|couramment)\b[^.;\n]{{0,15}}\b(?:{noms})\b{_PLUS}", texte):
            trouvees.append(cle)
    mots = re.findall(r"[a-z]+", texte)
    if len(mots) > 40 and sum(m in ("the", "and", "with", "you", "our", "for", "are", "your", "will") for m in mots) > 2 * sum(m in ("les", "des", "vous", "nous", "une", "pour", "avec", "dans", "est") for m in mots) + 5:
        trouvees.append("anglais")  # une annonce écrite en anglais demande de le lire
    return list(dict.fromkeys(trouvees))


def salaire_annuel(offre):
    """Le haut de la fourchette, en milliers d'euros par an. None si le salaire est absent ou à la journée."""
    texte = simplifier(offre.get("salaire"))
    mois = re.search(r"sur (\d{2})(?:[.,]\d+)? mois", texte)
    texte = re.sub(r"sur \d.*", "", texte)
    if not texte or re.search(r"\bjour|\btjm\b", texte):
        return None
    nombres = [float(n.replace(" ", "").replace("\u202f", "").replace(",", ".")) for n in re.findall(r"\d{1,3}(?: \d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?", texte)]
    if not nombres:
        return None
    haut = max(nombres)
    if re.search(r"mensuel|/ ?mois|par mois", texte):
        haut *= int(mois.group(1)) if mois else 12
    elif re.search(r"horaire|/ ?h\b|par heure", texte):
        haut *= 1820
    elif haut < 1000:
        haut *= 1000  # « 55 k€ »
    return round(haut / 1000) if 5000 <= haut <= 1000000 else None


def employeur(offre, profil):
    """(« esn », « cabinet » ou « direct », explication)."""
    nom = nom_entreprise(offre.get("entreprise"))
    if nom and nom in _liste(profil.get("entreprises_ok")):
        return "direct", ""
    if nom and _dans(nom, _liste(ESN)):
        return "esn", "ESN ou société de conseil connue"
    if nom and _dans(nom, _liste(INTERMEDIAIRES)):
        return "cabinet", "Cabinet de recrutement ou intérim"
    texte = simplifier(offre.get("description"))
    indice = next((m for m in (re.search(p, texte) for p in INDICES_ESN) if m), None)
    if indice:
        return "cabinet" if "recrutement" in indice.group(0) else "esn", f"L'annonce parle de « {indice.group(0)} »"
    return "direct", ""


def raisons(offre, profil):
    """Pourquoi l'offre est écartée. Liste vide = offre gardée."""
    titre, nom, motifs = simplifier(offre.get("titre")), nom_entreprise(offre.get("entreprise")), []
    contrat, voulus = offre.get("contrat") or "", profil.get("contrats") or []
    if hors_zone(offre, profil):
        motifs.append("Hors de ta zone")
    if contrat and voulus and contrat not in voulus and not (contrat == "CDI intérimaire" and "Intérim" in voulus):
        motifs.append(f"Contrat : {contrat}")
    genre, pourquoi = employeur(offre, profil)
    if profil.get("employeur") == "direct" and genre != "direct":
        motifs.append(pourquoi)
    elif profil.get("employeur") == "esn" and genre != "esn":
        motifs.append("Pas repérée comme ESN")
    distance = teletravail(offre)
    if profil.get("teletravail") == "complet" and distance != "complet" or profil.get("teletravail") == "possible" and not distance:
        motifs.append("Télétravail : pas assez, ou non précisé")
    if profil.get("autre_langue", "ecarter") == "ecarter":
        motifs += [f"{LANGUES[l][0]} exigé" for l in langues_exigees(offre) if l not in (profil.get("langues") or [])]
    salaire, demande = salaire_annuel(offre), annees(offre)
    if profil.get("salaire_min") and salaire and salaire < profil["salaire_min"]:
        motifs.append(f"Salaire : {salaire} k€ au maximum")
    if profil.get("annees_max") and demande and demande > profil["annees_max"]:
        motifs.append(f"{demande} ans d'expérience demandés")
    if nom and _dans(nom, _liste(profil.get("entreprises_bloquees"))):
        motifs.append("Entreprise que tu as bloquée")
    mot = next((m for m in profil.get("mots_exclus") or [] if m.strip() and contient(m, titre)), None)
    if mot:
        motifs.append(f"Titre avec « {mot} »")
    requis, texte = [m for m in profil.get("mots_requis") or [] if m.strip()], simplifier(f"{offre.get('titre')} {offre.get('description')}")
    if requis and not any(contient(m, texte) for m in requis):
        motifs.append("Aucun de tes mots-clés")
    return motifs


def langues_en_trop(offre, profil):
    if profil.get("autre_langue") != "baisser":
        return []
    return [LANGUES[l][0] for l in langues_exigees(offre) if l not in (profil.get("langues") or [])]


def alertes(offre, profil):
    """Points à vérifier, sans écarter l'offre."""
    points = []
    if not offre.get("contrat"):
        points.append("Contrat non précisé")
    if not nom_entreprise(offre.get("entreprise")):
        points.append("Entreprise non indiquée : ce peut être un intermédiaire")
    if hors_zone(offre, profil) is None:
        points.append("Lieu à vérifier")
    if profil.get("employeur") == "tous" and employeur(offre, profil)[0] != "direct":
        points.append(employeur(offre, profil)[1])
    return points + [f"{l} exigé" for l in langues_en_trop(offre, profil)]
