#!/usr/bin/env python3
"""JobRadar en ligne de commande. « python jobradar.py page » ouvre l'application."""
import argparse
import json
import sys
import webbrowser
from pathlib import Path

from moteur import claude, cv, serveur, sources, stockage

if sys.version_info < (3, 10):
    sys.exit("Python 3.10 ou plus récent est nécessaire.")


def montrer(valeur):
    print(json.dumps(valeur, ensure_ascii=False, indent=1))


def main(argv=None):
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(encoding="utf-8")
    a = argparse.ArgumentParser(prog="jobradar.py", description=__doc__)
    s = a.add_subparsers(dest="action", required=True)
    x = s.add_parser("page", help="ouvrir l'application"); x.add_argument("--port", type=int, default=8787); x.add_argument("--sans-navigateur", action="store_true")
    x = s.add_parser("cv", help="importer un CV"); x.add_argument("fichier")
    x = s.add_parser("profil", help="voir le profil, ou l'enrichir avec un fichier JSON"); x.add_argument("fichier", nargs="?")
    x = s.add_parser("chercher", help="chercher de nouvelles offres"); x.add_argument("--jours", type=int, help="sinon, la durée des réglages")
    x = s.add_parser("liste", help="lister les offres"); x.add_argument("--statut", choices=stockage.STATUTS); x.add_argument("--ecartees", action="store_true"); x.add_argument("--max", type=int, default=20)
    x = s.add_parser("voir", help="une offre complète"); x.add_argument("id")
    x = s.add_parser("consigne", help="la demande à traiter par Claude"); x.add_argument("id"); x.add_argument("genre", choices=claude.DEMANDES)
    x = s.add_parser("texte", help="enregistrer un texte rédigé"); x.add_argument("id"); x.add_argument("genre", choices=claude.DEMANDES); x.add_argument("fichier")
    x = s.add_parser("statut", help="changer le statut"); x.add_argument("id"); x.add_argument("statut", choices=stockage.STATUTS); x.add_argument("--entretien", help="AAAA-MM-JJTHH:MM")
    x = s.add_parser("ajouter", help="ajouter une annonce copiée (fichier JSON)"); x.add_argument("fichier")
    o = a.parse_args(argv)
    lire = lambda: Path(o.fichier).expanduser().read_text(encoding="utf-8-sig")
    try:
        if o.action == "page":
            try:
                srv = serveur.creer(o.port)
            except OSError:
                raise ValueError(f"Le port {o.port} est occupé : l'application est peut-être déjà ouverte sur http://127.0.0.1:{o.port}") from None
            adresse = f"http://127.0.0.1:{srv.server_address[1]}"
            print(f"JobRadar : {adresse}\nLaisse cette fenêtre ouverte. Ctrl + C pour arrêter.", flush=True)
            if not o.sans_navigateur:
                webbrowser.open(adresse)
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                pass
        elif o.action == "cv":
            f = Path(o.fichier).expanduser()
            texte = cv.lire(f.name, f.read_bytes())
            stockage.enregistrer_profil({"cv": texte})
            montrer({"repere": cv.reperer(texte), "texte": texte})
        elif o.action == "profil":
            montrer({k: v for k, v in (stockage.enregistrer_profil(json.loads(lire())) if o.fichier else stockage.profil()).items() if k != "cv"})
        elif o.action == "chercher":
            montrer(sources.chercher(o.jours))
        elif o.action == "liste":
            l = [x for x in stockage.offres() if bool(x["ecartee"]) == o.ecartees and (not o.statut or x["statut"] == o.statut)]
            montrer([{k: x[k] for k in ("id", "note", "statut", "titre", "entreprise", "lieu", "contrat", "date", "ecartee")} for x in l[:o.max]])
        elif o.action == "voir":
            montrer(stockage.offre(o.id))
        elif o.action == "consigne":
            print(claude.REGLES + "\n\n" + claude.message(stockage.offre(o.id), o.genre, stockage.profil()["cv"]))
        elif o.action == "texte":
            print(claude.enregistrer(o.id, o.genre, lire()))
        elif o.action == "statut":
            stockage.modifier(o.id, statut=o.statut, **({"entretien": o.entretien} if o.entretien else {})); print("Enregistré")
        elif o.action == "ajouter":
            serveur.offre_collee(json.loads(lire())); print("Ajoutée")
    except (ValueError, KeyError, OSError) as e:
        sys.exit(f"Erreur : {e}")


if __name__ == "__main__":
    main()
