"""Petit serveur local : la page et ses actions. Accessible seulement depuis cet ordinateur."""
import base64
import html
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import claude, cv, sources, stockage
from .filtres import deviner_contrat

PAGE = Path(__file__).with_name("page.html")
TAILLE = 7 * 1024 * 1024
UN_SEUL = threading.Lock()


def etat():
    acces = stockage.cles()
    return {"profil": stockage.profil(), "offres": stockage.offres(), "recherche": stockage.info("recherche"),
            "cles": bool(acces["id"] and acces["secret"])}


def importer_cv(d):
    texte = cv.lire(str(d["nom"]), base64.b64decode(d["contenu"], validate=True))
    p, vu = stockage.profil(), cv.reperer(texte)
    stockage.enregistrer_profil({"cv": texte, "competences": p["competences"] or vu["competences"], "annees": p["annees"] or vu["annees"]})


def offre_collee(d):
    titre, texte = str(d.get("titre") or "").strip(), str(d.get("description") or "").strip()
    if not titre or len(texte) < 40:
        raise ValueError("Il faut un titre et le texte de l'annonce")
    n = stockage.ajouter([{"source": "Ajout manuel", "titre": titre, "entreprise": str(d.get("entreprise") or ""), "lieu": str(d.get("lieu") or ""),
                           "url": str(d.get("url") or ""), "description": texte, "contrat": deviner_contrat(titre, texte), "date": stockage.aujourd_hui()}])
    if not n:
        raise ValueError("Cette offre est déjà dans ta liste")


def modifier(d):
    stockage.modifier(str(d["id"]), **{k: (int(bool(v)) if k == "forcee" else str(v)) for k, v in d.items() if k in ("statut", "memo", "entretien", "forcee")})


def longue(action):
    if not UN_SEUL.acquire(blocking=False):
        raise ValueError("Une demande est déjà en cours, attends qu'elle se termine")
    try:
        action()
    finally:
        UN_SEUL.release()


ACTIONS = {
    "/api/profil": lambda d: stockage.enregistrer_profil(d),
    "/api/cles": lambda d: stockage.enregistrer_cles(str(d.get("id") or ""), str(d.get("secret") or "")),
    "/api/cv": importer_cv, "/api/offre": offre_collee, "/api/modifier": modifier,
    "/api/remettre": lambda d: stockage.enregistrer_profil(stockage.REGLAGES),
    "/api/chercher": lambda d: longue(sources.chercher),
    "/api/rediger": lambda d: longue(lambda: claude.rediger(str(d["id"]), str(d["genre"]))),
}


def page_cv(ident):
    contenu = stockage.offre(ident)["textes"].get("cv")
    if not contenu:
        raise ValueError("Ce CV n'est pas encore créé")
    c, e = json.loads(contenu), html.escape
    contact = " · ".join(dict.fromkeys(_contacts(stockage.profil()["cv"])))
    exp = "".join(f"<article><h3>{e(x['poste'])}<span>{e(x['dates'])}</span></h3><p class=ou>{e(x['entreprise'])}</p><ul>{''.join(f'<li>{e(p)}</li>' for p in x['points'])}</ul></article>" for x in c["experiences"])
    def bloc(titre, corps):
        return f"<section><h2>{titre}</h2>{corps}</section>" if corps else ""
    return f"""<!doctype html><html lang=fr><meta charset=utf-8><meta name=viewport content="width=device-width"><title>CV {e(c['nom'])}</title><style>
@page{{size:A4;margin:15mm}}body{{font:11pt/1.4 Arial,sans-serif;color:#111;max-width:180mm;margin:12mm auto;padding:0 5mm}}h1{{margin:0;font-size:22pt}}h2{{font-size:12pt;border-bottom:1px solid #111;margin:14px 0 6px}}
h3{{font-size:11pt;margin:8px 0 0;display:flex;justify-content:space-between;gap:12px}}h3 span,.ou{{font-weight:400;color:#444}}p{{margin:2px 0}}ul{{margin:4px 0;padding-left:18px}}aside{{background:#fff3cd;padding:10px 14px;margin-bottom:16px}}@media print{{aside{{display:none}}body{{margin:0;padding:0}}}}</style>
<aside><b>Pour l'enregistrer en PDF :</b> Ctrl + P, puis « Enregistrer au format PDF ».{('<br><b>À vérifier, absent de ton CV d’origine :</b> ' + e(', '.join(c['a_verifier']))) if c['a_verifier'] else ''}</aside>
<h1>{e(c['nom'])}</h1><p>{e(c['titre'])}</p><p>{e(contact)}</p>{bloc('Profil', f"<p>{e(c['resume'])}</p>" if c['resume'] else '')}{bloc('Compétences', f"<p>{e(', '.join(c['competences']))}</p>" if c['competences'] else '')}
{bloc('Expériences', exp)}{bloc('Formation', ''.join(f'<p>{e(x)}</p>' for x in c['formations']))}{bloc('Langues', f"<p>{e(', '.join(c['langues']))}</p>" if c['langues'] else '')}</html>"""


def _contacts(texte):
    return re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", texte)[:1] + [t.strip() for t in re.findall(r"(?<!\d)(?:\+\d{2,3}|0)[\s.()-]*\d(?:[\s.-]*\d{2}){4}(?!\d)", texte)[:1]]


class Requete(BaseHTTPRequestHandler):
    def _permis(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _repondre(self, code, corps, genre="application/json"):
        corps = corps if isinstance(corps, bytes) else corps.encode()
        self.send_response(code)
        for k, v in {"Content-Type": f"{genre}; charset=utf-8", "Content-Length": str(len(corps)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corps)

    def _json(self, code, valeur):
        self._repondre(code, json.dumps(valeur, ensure_ascii=False))

    def do_GET(self):
        if not self._permis():
            return self._json(403, {"erreur": "Accès refusé"})
        try:
            if self.path == "/":
                self._repondre(200, PAGE.read_bytes(), "text/html")
            elif self.path == "/api/etat":
                self._json(200, etat())
            elif self.path.startswith("/cv/"):
                self._repondre(200, page_cv(self.path[4:]), "text/html")
            else:
                self._json(404, {"erreur": "Page introuvable"})
        except ValueError as e:
            self._json(404, {"erreur": str(e)})

    def do_POST(self):
        # L'en-tête maison ne peut pas être envoyé par un autre site ouvert dans le navigateur.
        if not self._permis() or self.headers.get("X-JobRadar") != "1":
            return self._json(403, {"erreur": "Accès refusé"})
        action = ACTIONS.get(self.path)
        if not action:
            return self._json(404, {"erreur": "Action introuvable"})
        try:
            taille = int(self.headers.get("Content-Length") or 0)
            if not 0 <= taille <= TAILLE:
                return self._json(413, {"erreur": "Envoi trop lourd"})
            donnees = json.loads(self.rfile.read(taille) or b"{}")
            if not isinstance(donnees, dict):
                raise ValueError("Demande incorrecte")
            action(donnees)
            self._json(200, etat())
        except KeyError as e:
            self._json(400, {"erreur": f"Information manquante : {e.args[0]}"})
        except (ValueError, TypeError) as e:
            self._json(400, {"erreur": str(e)})
        except Exception as e:
            print("Erreur :", repr(e))
            self._json(500, {"erreur": "Erreur inattendue, regarde le terminal"})

    def log_message(self, *a):
        pass


def creer(port=8787):
    return ThreadingHTTPServer(("127.0.0.1", port), Requete)
