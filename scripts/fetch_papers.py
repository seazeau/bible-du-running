#!/usr/bin/env python3
"""
Auto-alimentation 100 % autonome en VRAIES ÉTUDES COMPLÈTES (Open Access & PDF)
pour La Bible du Running — Zéro IA, zéro clé API requise.

Sources officielles en accès libre :
  1. Europe PMC / PubMed Central (OPEN_ACCESS:y) :
     - Récupère le texte intégral officiel XML (Abstract, Introduction, Méthodes,
       Résultats, Discussion / Conclusion) + lien PDF direct PMC.
  2. HAL / TEL (Archive ouverte française) :
     - Récupère les vraies thèses de doctorat en sciences du sport / course à pied
       avec leur lien PDF intégral direct (`fileMain_s`).

Usage :
  python3 scripts/fetch_papers.py --limit 3 --max-new 8 --auto-publish
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REFS_PATH = ROOT / "data" / "references.json"
USER_AGENT = "LaBibleDuRunning/3.0 (OpenAccessFullText; https://github.com/seazeau/bible-du-running)"

EPMC_QUERIES = [
    ("physio", '(TITLE:"running economy" OR TITLE:"polarized training" OR TITLE:"lactate threshold" OR TITLE:"marathon") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("biomeca", '(TITLE:"running shoes" OR TITLE:"step rate" OR TITLE:"foot strike" OR TITLE:"running biomechanics") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("blessures", '(TITLE:"running-related injuries" OR TITLE:"Achilles tendinopathy" OR TITLE:"medial tibial stress") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("nutrition", '(TITLE:"carbohydrate" OR TITLE:"hydration" OR TITLE:"heat acclimation" OR TITLE:"relative energy deficiency") AND ("runners" OR "marathon") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("psycho", '(TITLE:"trail running" OR TITLE:"ultra-marathon" OR TITLE:"ultramarathon" OR TITLE:"masters runners") AND OPEN_ACCESS:y AND HAS_FT:y'),
]

HAL_THESIS_QUERIES = [
    ("psycho", '"trail" OR "ultra-trail" OR "marathon"'),
    ("biomeca", '"course à pied" AND ("biomécanique" OR "foulée" OR "rendement")'),
    ("blessures", '"course à pied" AND ("blessure" OR "tendon" OR "fatigue")'),
]


def http_get(url: str, timeout: int = 25, accept: str = "application/json") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_get_json(url: str, timeout: int = 25) -> Any:
    return json.loads(http_get(url, timeout=timeout).decode("utf-8"))


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:48] or f"ref-{int(time.time())}"


def clean_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def infer_type_and_evidence(title: str) -> tuple[str, str]:
    t = title.lower()
    if "consensus" in t or "position stand" in t:
        return "Consensus", "A"
    if "meta-analysis" in t or "systematic review" in t:
        return "Méta-analyse / Revue", "A"
    if "review" in t:
        return "Méta-analyse / Revue", "B"
    return "Article scientifique", "B"


def fetch_epmc_fulltext_sections(pmcid: str) -> list[dict[str, str]]:
    """Télécharge le XML JATS officiel de Europe PMC et extrait les vraies sections intégrales."""
    url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/{urllib.parse.quote(pmcid)}/fullTextXML"
    try:
        xml_bytes = http_get(url, timeout=25, accept="application/xml")
        root = ET.fromstring(xml_bytes)
    except Exception as exc:
        print(f"[EuropePMC XML] Impossible pour {pmcid}: {exc}", file=sys.stderr)
        return []

    sections: list[dict[str, str]] = []

    # 1. Abstract officiel complet (sans troncature)
    abs_el = root.find(".//abstract")
    if abs_el is not None:
        abs_paras = [clean_ws("".join(p.itertext())) for p in abs_el.findall(".//p")]
        abs_text = "\n\n".join(p for p in abs_paras if p) or clean_ws(" ".join(abs_el.itertext()))
        if len(abs_text) > 40:
            sections.append({"heading": "Abstract officiel", "content": abs_text})

    # 2. TOUTES les sections du corps de l'étude (Introduction, Methods, Results, Discussion, Conclusion) — 0 troncature
    body = root.find(".//body")
    if body is not None:
        top_secs = body.findall("./sec")
        if top_secs:
            for sec in top_secs:
                heading_el = sec.find("./title")
                heading = clean_ws("".join(heading_el.itertext())) if heading_el is not None else f"Section {len(sections) + 1}"
                paragraphs = []
                for p in sec.findall(".//p"):
                    txt = clean_ws("".join(p.itertext()))
                    if len(txt) > 20:
                        paragraphs.append(txt)
                if paragraphs:
                    sections.append({
                        "heading": heading,
                        "content": "\n\n".join(paragraphs),
                    })
        else:
            # Certains articles PMC ont des <p> directement sous <body>
            paragraphs = [clean_ws("".join(p.itertext())) for p in body.findall(".//p") if len(clean_ws("".join(p.itertext()))) > 20]
            if paragraphs:
                sections.append({"heading": "Texte intégral", "content": "\n\n".join(paragraphs)})

    return sections


def fetch_europe_pmc(limit_per_domain: int = 3) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for domain, query in EPMC_QUERIES:
        params = urllib.parse.urlencode({
            "query": query,
            "resultType": "core",
            "pageSize": str(limit_per_domain),
            "sort": "CITED desc",
            "format": "json",
        })
        url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?{params}"
        try:
            payload = http_get_json(url)
        except Exception as exc:
            print(f"[EuropePMC] Erreur ({domain}): {exc}", file=sys.stderr)
            continue

        for art in payload.get("resultList", {}).get("result", []):
            title = clean_ws(art.get("title") or "").rstrip(".")
            pmcid = (art.get("pmcid") or "").strip()
            if not title or not pmcid:
                continue

            authors = clean_ws(art.get("authorString") or "Auteurs non renseignés")
            year = int(art.get("pubYear") or datetime.now().year)
            journal = clean_ws((art.get("journalInfo") or {}).get("journal", {}).get("title") or art.get("journalTitle") or "Europe PMC")
            doi = (art.get("doi") or "").strip()
            citations = int(art.get("citedByCount") or 0)
            abstract = clean_ws(re.sub(r"<[^>]+>", " ", art.get("abstractText") or ""))

            sections = fetch_epmc_fulltext_sections(pmcid)
            if not sections and abstract:
                sections = [{"heading": "Abstract officiel", "content": abstract}]
            if not sections:
                continue

            ref_type, evidence = infer_type_and_evidence(title)
            pdf_url = f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf"
            article_url = f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/"

            results.append({
                "id": f"pmc-{pmcid.lower()}",
                "title": title,
                "authors": authors,
                "year": year,
                "journal": journal,
                "doi": doi or pmcid,
                "url": article_url,
                "pdfUrl": pdf_url,
                "openAccess": True,
                "domain": domain,
                "type": ref_type,
                "evidence": evidence,
                "metric": f"Open Access intégral · {citations} citations · {pmcid}",
                "summary": abstract[:520] + ("…" if len(abstract) > 520 else "") if abstract else sections[0]["content"][:400],
                "fullTextSections": sections,
                "takeaways": [],
                "limits": "",
                "tags": ["open access", "texte intégral", "PDF", str(year)],
            })
            time.sleep(0.25)
    return results


def fetch_hal_theses(limit_per_query: int = 2) -> list[dict[str, Any]]:
    """Récupère de vraies thèses de doctorat françaises en texte intégral PDF via l'API HAL/TEL."""
    results: list[dict[str, Any]] = []
    for domain, query in HAL_THESIS_QUERIES:
        params = urllib.parse.urlencode({
            "q": query,
            "fq": ["docType_s:THESE", "fileMain_s:*"],
            "fl": "halId_s,title_s,authFullName_s,producedDateY_i,abstract_s,fileMain_s,uri_s,authorityInstitution_s",
            "rows": str(limit_per_query),
            "sort": "producedDateY_i desc",
            "wt": "json",
        }, doseq=True)
        url = f"https://api.archives-ouvertes.fr/search/?{params}"
        try:
            payload = http_get_json(url)
        except Exception as exc:
            print(f"[HAL] Erreur ({domain}): {exc}", file=sys.stderr)
            continue

        for doc in payload.get("response", {}).get("docs", []):
            hal_id = (doc.get("halId_s") or "").strip()
            titles = doc.get("title_s") or []
            title = clean_ws(titles[0] if isinstance(titles, list) and titles else str(titles))
            pdf_url = (doc.get("fileMain_s") or "").strip()
            if not hal_id or not title or not pdf_url:
                continue

            authors_raw = doc.get("authFullName_s") or []
            authors = ", ".join(authors_raw[:4]) if isinstance(authors_raw, list) else str(authors_raw)
            year = int(doc.get("producedDateY_i") or datetime.now().year)
            insts = doc.get("authorityInstitution_s") or []
            inst = insts[0] if isinstance(insts, list) and insts else "Université française"
            abstracts = doc.get("abstract_s") or []
            abstract = clean_ws(abstracts[0] if isinstance(abstracts, list) and abstracts else str(abstracts))

            sections = []
            if abstract:
                sections.append({"heading": "Résumé officiel de la thèse", "content": abstract})

            results.append({
                "id": f"hal-{slugify(hal_id)}",
                "title": title,
                "authors": authors or "Doctorant(e)",
                "year": year,
                "journal": f"Thèse de doctorat (HAL/TEL) — {inst}",
                "doi": hal_id,
                "url": doc.get("uri_s") or f"https://theses.hal.science/{hal_id}",
                "pdfUrl": pdf_url,
                "openAccess": True,
                "domain": domain,
                "type": "Thèse de doctorat",
                "evidence": "C",
                "metric": f"Thèse intégrale PDF · {inst}",
                "summary": abstract[:520] + ("…" if len(abstract) > 520 else "") if abstract else "Thèse de doctorat complète disponible en PDF intégral sur HAL/TEL.",
                "fullTextSections": sections,
                "takeaways": [],
                "limits": "",
                "tags": ["thèse française", "PDF intégral", "HAL", str(year)],
            })
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-alimentation en études complètes Open Access & PDF")
    parser.add_argument("--limit", type=int, default=3, help="Nombre max d'études par domaine")
    parser.add_argument("--max-new", type=int, default=10, help="Plafond de nouvelles études ajoutées par exécution")
    parser.add_argument("--auto-publish", action="store_true", help="Publier directement dans data/references.json")
    args = parser.parse_args()

    existing_refs = load_json(REFS_PATH, [])
    known_ids = {r["id"] for r in existing_refs}
    known_dois = {r.get("doi", "").lower() for r in existing_refs if r.get("doi")}
    known_titles = {r.get("title", "").lower().strip() for r in existing_refs}

    candidates = fetch_europe_pmc(limit_per_domain=args.limit) + fetch_hal_theses(limit_per_query=2)

    added: list[dict[str, Any]] = []
    for item in candidates:
        doi_low = (item.get("doi") or "").lower()
        title_low = (item.get("title") or "").lower().strip()
        if item["id"] in known_ids or (doi_low and doi_low in known_dois) or title_low in known_titles:
            continue
        added.append(item)
        known_ids.add(item["id"])
        if doi_low:
            known_dois.add(doi_low)
        known_titles.add(title_low)
        if len(added) >= args.max_new:
            break

    if not added:
        print("Aucune nouvelle étude Open Access à ajouter aujourd'hui.")
        return

    updated = added + existing_refs
    save_json(REFS_PATH, updated)
    print(f"Auto-alimentation réussie : +{len(added)} vraie(s) étude(s) complète(s) publiée(s) dans {REFS_PATH} (total : {len(updated)}).")


if __name__ == "__main__":
    main()
