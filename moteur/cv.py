"""Lire un CV (PDF, Word, texte) et y repérer des compétences et des années d'expérience."""
import io
import re
import zipfile
from xml.etree import ElementTree

from .filtres import contient, simplifier

CONNUES = """Python; Java; Kotlin; JavaScript; TypeScript; Angular; React; Vue.js; Node.js; Spring Boot; PHP; Symfony; C#; .NET; C++; Go; Rust;
SQL; PostgreSQL; MySQL; Oracle; MongoDB; Redis; Kafka; Elasticsearch; Docker; Kubernetes; OpenShift; Helm; ArgoCD; Jenkins; GitLab; GitHub Actions;
Ansible; Terraform; Prometheus; Grafana; SonarQube; Artifactory; Nexus; Linux; Bash; Git; Bitbucket; Jira; AWS; Azure; GCP; Vault; Maven; CI/CD;
Power BI; Tableau; Excel; SAP; Salesforce; Figma; Photoshop; SEO; Google Analytics; HubSpot; Scrum; Agile; Comptabilité; Gestion de projet"""
LIMITE = 4 * 1024 * 1024


def lire(nom, octets):
    if len(octets) > LIMITE:
        raise ValueError("Fichier trop lourd : 4 Mo maximum")
    genre = nom.lower().rsplit(".", 1)[-1]
    if genre == "pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("Lecture PDF absente : lance « pip install pypdf », ou utilise un CV Word") from None
        try:
            texte = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(octets)).pages)
        except Exception:
            raise ValueError("Ce PDF est illisible") from None
    elif genre == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(octets)) as z:
                if z.getinfo("word/document.xml").file_size > 20 * 1024 * 1024:
                    raise ValueError("Document trop volumineux")
                arbre = ElementTree.fromstring(z.read("word/document.xml"))
        except (KeyError, zipfile.BadZipFile, ElementTree.ParseError):
            raise ValueError("Ce fichier Word est illisible") from None
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        texte = "\n".join("".join(t.text or "" for t in p.iter(w + "t")) for p in arbre.iter(w + "p"))
    elif genre in ("txt", "md"):
        texte = octets.decode("utf-8", errors="replace")
    else:
        raise ValueError("Format accepté : PDF, DOCX, TXT ou MD")
    texte = re.sub(r"\n{3,}", "\n\n", texte).strip()
    if len(texte) < 100:
        raise ValueError("Presque aucun texte trouvé : ce CV est peut-être une image scannée")
    return texte


def reperer(texte):
    propre = simplifier(texte)
    comps = [c for c in (" ".join(x.split()) for x in CONNUES.split(";")) if contient(c, propre)]
    ans = re.search(r"(\d{1,2})\s*(?:\+\s*)?ans?\s+d.experience", propre)
    return {"competences": comps, "annees": int(ans.group(1)) if ans else 0}
