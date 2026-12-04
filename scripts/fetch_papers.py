#!/usr/bin/env python3
"""
Auto-alimentation 100 % autonome pour La Bible du Running.

Pipeline complet (zéro dépendance externe, bibliothèque standard Python 3.12) :
  1. Collecte automatique des nouvelles études & thèses + leurs abstracts réels :
     - OpenAlex (reconstruction de l'abstract + filtrage par citations/date)
     - PubMed / NCBI E-utilities (esearch + efetch XML)
     - Theses.fr (thèses françaises avec résumé officiel)
  2. Déduplication stricte (DOI + titre normalisé) avec data/references.json
  3. Synthèse éditoriale automatique en français via Gemini API (GEMINI_API_KEY)
     -> génère metric, summary, takeaways, limits, evidence (A/B/C) et tags
     (avec repli propre sur l'abstract officiel si GEMINI_API_KEY n'est pas configurée)
  4. Publication directe dans data/references.json (--auto-publish) ou brouillons (--drafts)

Usage :
  python3 scripts/fetch_papers.py --limit 2 --auto-publish
  python3 scripts/fetch_papers.py --limit 3                 # Mode brouillons (data/inbox_drafts.json)
  python3 scripts/fetch_papers.py --merge                   # Fusionner les brouillons validés
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REFS_PATH = ROOT / "data" / "references.json"
INBOX_PATH = ROOT / "data" / "inbox_drafts.json"

USER_AGENT = "LaBibleDuRunning/2.0 (https://github.com)"

OPENALEX_QUERIES = [
    ("physio", "running economy OR polarized training OR threshold training endurance runners"),
    ("biomeca", "carbon fiber plate running shoes OR running cadence biomechanics"),
    ("blessures", "running-related injuries prevention OR Achilles tendinopathy runners"),
    ("nutrition", "carbohydrate intake marathon OR relative energy deficiency sport runners"),
    ("psycho", "trail running OR ultra-marathon neuromuscular fatigue OR masters runners"),
]

PUBMED_QUERIES = [
    ("physio", '("marathon"[Title/Abstract] OR "distance runners"[Title/Abstract]) AND ("running economy"[Title/Abstract] OR "lactate threshold"[Title/Abstract])'),
    ("blessures", '("running-related injuries"[Title/Abstract] OR "Achilles tendinopathy"[Title/Abstract]) AND ("runners"[Title/Abstract])'),
    ("psycho", '("trail running"[Title/Abstract] OR "ultra-marathon"[Title/Abstract]) AND ("fatigue"[Title/Abstract] OR "performance"[Title/Abstract])'),
]

THESES_QUERIES = [
    ("psycho", "trail running OR ultra-trail"),
    ("biomeca", "course à pied biomécanique OR économie de course"),
]


def http_get(url: str, timeout: int = 20, accept: str = "application/json") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_get_json(url: str, timeout: int = 20) -> Any:
    return json.loads(http_get(url, timeout=timeout).decode("utf-8"))


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:48] or f"ref-{int(time.time())}"


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not inverted_index:
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inverted_index.items():
        for pos in positions:
            pos_map[pos] = word
    return " ".join(pos_map[i] for i in sorted(pos_map))


def infer_type_and_evidence(title: str, pub_type: str = "") -> tuple[str, str]:
    t = title.lower()
    if "consensus" in t or "position stand" in t:
        return "Consensus", "A"
    if "meta-analysis" in t or "systematic review" in t:
        return "Méta-analyse / Revue", "A"
    if "review" in t or pub_type == "review":
        return "Méta-analyse / Revue", "B"
    return "Article scientifique", "B"


def fetch_openalex(limit_per_domain: int = 2) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for domain, query in OPENALEX_QUERIES:
        params = urllib.parse.urlencode({
            "search": query,
            "filter": "from_publication_date:2022-01-01,type:article|review,has_abstract:true",
            "sort": "cited_by_count:desc",
            "per-page": str(limit_per_domain),
        })
        url = f"https://api.openalex.org/works?{params}"
        try:
            payload = http_get_json(url)
        except Exception as exc:
            print(f"[OpenAlex] Erreur ({domain}): {exc}", file=sys.stderr)
            continue

        for work in payload.get("results", []):
            title = (work.get("title") or "").strip()
            abstract = reconstruct_openalex_abstract(work.get("abstract_inverted_index")).strip()
            if not title or len(abstract) < 80:
                continue
            doi = (work.get("doi") or "").replace("https://doi.org/", "").strip()
            year = int(work.get("publication_year") or datetime.now().year)
            authorships = work.get("authorships") or []
            authors = ", ".join(
                a.get("author", {}).get("display_name", "")
                for a in authorships[:4]
                if a.get("author", {}).get("display_name")
            )
            if len(authorships) > 4:
                authors += " et al."
            source_name = ((work.get("primary_location") or {}).get("source") or {}).get("display_name", "Revue scientifique")
            landing_url = (
                (work.get("primary_location") or {}).get("landing_page_url")
                or (f"https://doi.org/{doi}" if doi else work.get("id", ""))
            )
            ref_type, evidence = infer_type_and_evidence(title, work.get("type", ""))
            results.append({
                "id": f"oa-{slugify(title)}-{year}",
                "title": title,
                "authors": authors or "Auteurs non renseignés",
                "year": year,
                "journal": source_name,
                "doi": doi,
                "url": landing_url,
                "domain": domain,
                "type": ref_type,
                "evidence": evidence,
                "raw_abstract": abstract,
                "citations": work.get("cited_by_count", 0),
            })
    return results


def fetch_pubmed(limit_per_query: int = 2) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for domain, term in PUBMED_QUERIES:
        search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?" + urllib.parse.urlencode({
            "db": "pubmed",
            "term": term,
            "retmax": str(limit_per_query),
            "sort": "pub+date",
            "retmode": "json",
        })
        try:
            search_data = http_get_json(search_url)
            pmids = search_data.get("esearchresult", {}).get("idlist", [])
            if not pmids:
                continue
            fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?" + urllib.parse.urlencode({
                "db": "pubmed",
                "id": ",".join(pmids),
                "retmode": "xml",
            })
            xml_bytes = http_get(fetch_url, accept="application/xml")
            root = ET.fromstring(xml_bytes)
        except Exception as exc:
            print(f"[PubMed] Erreur ({domain}): {exc}", file=sys.stderr)
            continue

        for art in root.findall(".//PubmedArticle"):
            pmid = (art.findtext(".//MedlineCitation/PMID") or "").strip()
            title = "".join(art.find(".//ArticleTitle").itertext()).strip().rstrip(".") if art.find(".//ArticleTitle") is not None else ""
            abs_parts = ["".join(el.itertext()).strip() for el in art.findall(".//Abstract/AbstractText")]
            abstract = " ".join(p for p in abs_parts if p)
            if not title or len(abstract) < 80:
                continue

            author_list = []
            for au in art.findall(".//AuthorList/Author")[:4]:
                last = (au.findtext("LastName") or "").strip()
                init = (au.findtext("Initials") or "").strip()
                if last:
                    author_list.append(f"{last} {init}".strip())
            if len(art.findall(".//AuthorList/Author")) > 4:
                author_list.append("et al.")
            authors = ", ".join(author_list) or "Auteurs non renseignés"

            journal = (art.findtext(".//Journal/Title") or "PubMed").strip()
            year_txt = art.findtext(".//JournalIssue/PubDate/Year") or art.findtext(".//JournalIssue/PubDate/MedlineDate") or str(datetime.now().year)
            ym = re.search(r"(19|20)\d{2}", year_txt)
            year = int(ym.group(0)) if ym else datetime.now().year

            doi = ""
            for aid in art.findall(".//ArticleIdList/ArticleId"):
                if aid.attrib.get("IdType") == "doi" and aid.text:
                    doi = aid.text.strip()
                    break

            ref_type, evidence = infer_type_and_evidence(title)
            results.append({
                "id": f"pm-{pmid}",
                "title": title,
                "authors": authors,
                "year": year,
                "journal": journal,
                "doi": doi or f"PMID:{pmid}",
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                "domain": domain,
                "type": ref_type,
                "evidence": evidence,
                "raw_abstract": abstract,
            })
        time.sleep(0.35)
    return results


def fetch_theses_fr(limit_per_query: int = 2) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for domain, query in THESES_QUERIES:
        url = "https://theses.fr/api/v1/theses/recherche/?" + urllib.parse.urlencode({"q": query, "nombre": str(limit_per_query)})
        try:
            payload = http_get_json(url)
        except Exception as exc:
            print(f"[Theses.fr] Erreur ({query}): {exc}", file=sys.stderr)
            continue

        for th in payload.get("theses", []):
            title = (th.get("titrePrincipal") or "").strip()
            nnt = (th.get("id") or "").strip()
            if not title or not nnt:
                continue
            auteurs = ", ".join(
                f"{a.get('prenom', '')} {a.get('nom', '')}".strip()
                for a in (th.get("auteurs") or [])
            ) or "Doctorant(e)"
            etab = (th.get("etabSoutenanceN") or "Université française").strip()
            date_str = str(th.get("dateSoutenance") or th.get("datePremiereInscriptionDoctorat") or datetime.now().year)
            ym = re.search(r"(19|20)\d{2}", date_str)
            year = int(ym.group(0)) if ym else datetime.now().year
            resume = (th.get("resume") or {}).get("fr", "") if isinstance(th.get("resume"), dict) else ""

            results.append({
                "id": f"these-{slugify(nnt)}",
                "title": title,
                "authors": auteurs,
                "year": year,
                "journal": f"Thèse de doctorat — {etab}",
                "doi": nnt,
                "url": f"https://theses.fr/{nnt}",
                "domain": domain,
                "type": "Thèse de doctorat",
                "evidence": "C",
                "raw_abstract": resume or title,
            })
    return results


def enrich_with_gemini(item: dict[str, Any], api_key: str) -> dict[str, Any]:
    """Synthétise la fiche éditoriale en français via Gemini REST API (sortie JSON stricte)."""
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"

    prompt = (
        "Tu es rédacteur scientifique pour « La Bible du Running ». "
        "À partir du titre et de l'abstract ci-dessous, produis UNIQUEMENT un objet JSON valide en français avec les clés exactes : "
        '"metric" (une formule courte et percutante ≤ 70 caractères résumant le chiffre ou résultat clé), '
        '"summary" (synthèse rigoureuse de 2 à 3 phrases en français), '
        '"takeaways" (tableau de 3 applications pratiques concrètes pour coureur ou coach), '
        '"limits" (1 à 2 phrases sur les limites méthodologiques ou nuances), '
        '"evidence" ("A" pour méta-analyse/consensus, "B" pour étude contrôlée/revue, "C" pour thèse/étude pilote), '
        '"tags" (tableau de 4 à 5 mots-clés courts en français).\n\n'
        f"Titre : {item['title']}\n"
        f"Type : {item['type']} | Année : {item['year']} | Revue : {item['journal']}\n"
        f"Abstract : {item.get('raw_abstract', '')[:2500]}"
    )

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.25,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(raw_text)

    return {
        "id": item["id"],
        "title": item["title"],
        "authors": item["authors"],
        "year": item["year"],
        "journal": item["journal"],
        "doi": item["doi"],
        "url": item["url"],
        "domain": item["domain"],
        "type": item["type"],
        "evidence": parsed.get("evidence") if parsed.get("evidence") in ("A", "B", "C") else item["evidence"],
        "metric": str(parsed.get("metric") or f"Publication {item['year']}")[:90],
        "summary": str(parsed.get("summary") or "").strip(),
        "takeaways": [str(t).strip() for t in (parsed.get("takeaways") or []) if str(t).strip()][:4],
        "limits": str(parsed.get("limits") or "Résultats à interpréter selon le protocole et la population étudiée.").strip(),
        "tags": [str(t).strip() for t in (parsed.get("tags") or []) if str(t).strip()][:6],
    }


def fallback_card(item: dict[str, Any]) -> dict[str, Any]:
    abstract = (item.get("raw_abstract") or "").strip()
    snippet = (abstract[:320].rsplit(" ", 1)[0] + "…") if len(abstract) > 320 else abstract
    citations = item.get("citations")
    metric = f"{citations} citations · {item['year']}" if citations else f"{item['type']} · {item['year']}"
    return {
        "id": item["id"],
        "title": item["title"],
        "authors": item["authors"],
        "year": item["year"],
        "journal": item["journal"],
        "doi": item["doi"],
        "url": item["url"],
        "domain": item["domain"],
        "type": item["type"],
        "evidence": item["evidence"],
        "metric": metric,
        "summary": snippet or "Résumé scientifique disponible via la source originale.",
        "takeaways": ["Consulter la publication originale pour le protocole détaillé et l'application terrain."],
        "limits": "Fiche générée automatiquement sans clé GEMINI_API_KEY (résumé brut de l'éditeur).",
        "tags": [item["domain"], str(item["year"]), item["type"].lower()],
    }


def merge_approved() -> None:
    refs = load_json(REFS_PATH, [])
    inbox = load_json(INBOX_PATH, [])
    existing_ids = {r["id"] for r in refs}
    existing_dois = {r.get("doi", "").lower() for r in refs if r.get("doi")}

    approved = [d for d in inbox if d.get("approved") is True]
    remaining = [d for d in inbox if d.get("approved") is not True]

    added = 0
    for item in approved:
        clean = {k: v for k, v in item.items() if k not in ("approved", "raw_abstract", "citations")}
        doi_low = (clean.get("doi") or "").lower()
        if clean["id"] in existing_ids or (doi_low and doi_low in existing_dois):
            continue
        refs.insert(0, clean)
        existing_ids.add(clean["id"])
        if doi_low:
            existing_dois.add(doi_low)
        added += 1

    save_json(REFS_PATH, refs)
    save_json(INBOX_PATH, remaining)
    print(f"Fusion : +{added} référence(s) publiée(s) dans {REFS_PATH}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-alimentation scientifique pour La Bible du Running")
    parser.add_argument("--limit", type=int, default=2, help="Nombre max de candidats par requête")
    parser.add_argument("--max-new", type=int, default=8, help="Plafond de nouvelles fiches par exécution")
    parser.add_argument("--auto-publish", action="store_true", help="Publier directement dans data/references.json")
    parser.add_argument("--merge", action="store_true", help="Fusionner les brouillons validés dans data/references.json")
    args = parser.parse_args()

    if args.merge:
        merge_approved()
        return

    existing_refs = load_json(REFS_PATH, [])
    existing_inbox = load_json(INBOX_PATH, [])
    known_dois = {r.get("doi", "").lower() for r in existing_refs + existing_inbox if r.get("doi")}
    known_titles = {r.get("title", "").lower().strip() for r in existing_refs + existing_inbox}

    candidates = (
        fetch_openalex(limit_per_domain=args.limit)
        + fetch_pubmed(limit_per_query=args.limit)
        + fetch_theses_fr(limit_per_query=max(1, args.limit - 1))
    )

    unique_new: list[dict[str, Any]] = []
    for item in candidates:
        doi_low = (item.get("doi") or "").lower()
        title_low = (item.get("title") or "").lower().strip()
        if (doi_low and doi_low in known_dois) or title_low in known_titles:
            continue
        unique_new.append(item)
        if doi_low:
            known_dois.add(doi_low)
        known_titles.add(title_low)
        if len(unique_new) >= args.max_new:
            break

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    processed: list[dict[str, Any]] = []
    for item in unique_new:
        if api_key:
            try:
                card = enrich_with_gemini(item, api_key)
                time.sleep(0.8)
            except Exception as exc:
                print(f"[Gemini] Repli sur abstract brut pour {item['id']}: {exc}", file=sys.stderr)
                card = fallback_card(item)
        else:
            card = fallback_card(item)
        processed.append(card)

    if not processed:
        print("Aucune nouvelle publication à ajouter aujourd'hui.")
        return

    if args.auto_publish:
        updated = processed + existing_refs
        save_json(REFS_PATH, updated)
        print(f"Auto-publication réussie : +{len(processed)} nouvelle(s) fiche(s) publiée(s) dans {REFS_PATH} (total : {len(updated)}).")
    else:
        drafts = [{**c, "approved": False} for c in processed] + existing_inbox
        save_json(INBOX_PATH, drafts)
        print(f"Brouillons enregistrés : +{len(processed)} fiche(s) dans {INBOX_PATH}.")


if __name__ == "__main__":
    main()
