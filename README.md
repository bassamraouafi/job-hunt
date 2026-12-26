# JobRadar

Trouver un CDI chez l'employeur final, avec l'aide de Claude.

JobRadar est un plugin Claude Code avec sa propre page, ouverte sur ton ordinateur. Il cherche des offres en France, écarte les ESN et les contrats que tu ne veux pas, note chaque offre et t'aide à préparer ta candidature.

## Ce qu'il fait

- **Recherche** sur France Travail (API officielle). Indeed et LinkedIn en option.
- **Réglages** : lieu, télétravail, contrats, employeur direct ou ESN, langues exigées, salaire, expérience, mots-clés. Chaque choix s'applique tout de suite.
- **Offres écartées** : chacune garde sa raison et peut être reprise.
- **Note sur 100** expliquée : métier, compétences, expérience, langues.
- **Rédaction avec Claude** : analyse, CV adapté, e-mail, préparation d'entretien. Tout ajout suspect dans le CV est signalé.
- **Suivi** : à voir, gardées, postulé, entretiens, closes, écartées.
- **Annonces copiées** : colle une offre vue ailleurs, elle passe par les mêmes filtres.

Il n'envoie jamais de candidature à ta place.

## Installer

Il faut [Claude Code](https://code.claude.com/docs), connecté à ton compte, et [Python](https://www.python.org/downloads/) 3.10 ou plus récent.

```bash
claude plugin marketplace add bassamraouafi/jobradar
claude plugin install jobradar@jobradar
pip install pypdf
```

Ouvre une nouvelle session Claude et tape `/jobradar:demarrer`.

| Commande | Rôle |
|---|---|
| `/jobradar:demarrer` | Lire le CV, créer le profil, ouvrir la page |
| `/jobradar:chercher` | Trouver de nouvelles offres |
| `/jobradar:candidater` | Préparer une candidature |
| `/jobradar:suivi` | Faire le point |

La page s'ouvre aussi sans plugin : `python jobradar.py page`, ou `lancer.bat` sous Windows.

### France Travail

Crée un compte sur [francetravail.io](https://francetravail.io), ajoute une application et l'API « Offres d'emploi », puis saisis l'identifiant et la clé dans « Réglages ». Ne les publie jamais.

### Indeed et LinkedIn

`pip install python-jobspy`, puis active-les dans « Réglages ». Ces sites peuvent bloquer la lecture automatique, et LinkedIn l'interdit dans ses conditions.

## Tes données

Le profil, les offres et les identifiants restent dans le dossier `.jobradar` de ton compte utilisateur. Quand tu demandes une rédaction depuis la page, le texte du CV et de l'annonce part à Claude, sans ton e-mail ni ton téléphone. Dans une conversation Claude, le CV importé est lu en entier.

## Limites

Les filtres lisent le texte des annonces : ils peuvent laisser passer une ESN ou mal comprendre une langue exigée. Une information absente (salaire, contrat, lieu) n'écarte pas l'offre, sauf pour le télétravail et les mots-clés. La page fonctionne sur l'ordinateur où elle est lancée, pas à distance sur un téléphone.

## Tests

```bash
pip install pytest pypdf
pytest
```

## Licence

[MIT](LICENSE), © 2026 Bassam Raouafi. Modules utilisés, non inclus : pypdf (BSD) et python-jobspy (MIT).
