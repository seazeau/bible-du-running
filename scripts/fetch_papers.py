#!/usr/bin/env python3
"""
Auto-alimentation 100 % autonome et STRICTEMENT FILTRÉE COURSE À PIED
en vraies études complètes Open Access (Europe PMC) & thèses françaises PDF (HAL/TEL).

Zéro IA, zéro clé API, zéro hors-sujet.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REFS_PATH = ROOT / "data" / "references.json"
USER_AGENT = "LaBibleDuRunning/5.0 (StrictRunningOpenAccess; https://github.com/seazeau/bible-du-running)"

# Chaque requête exige explicitement un terme running/marathon/trail DANS LE TITRE
EPMC_QUERIES = [
    ("physio", '(TITLE:"running economy" OR TITLE:"polarized training" OR TITLE:"distance runners" OR TITLE:"endurance runners" OR TITLE:"marathon runners") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("physio", '(TITLE:"marathon" OR TITLE:"half-marathon" OR TITLE:"distance running") AND (TITLE:"training" OR TITLE:"VO2max" OR TITLE:"lactate" OR TITLE:"threshold" OR TITLE:"pacing" OR TITLE:"altitude") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("biomeca", '(TITLE:"running shoes" OR TITLE:"running footwear" OR TITLE:"running biomechanics" OR TITLE:"running cadence" OR TITLE:"barefoot running") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("biomeca", '(TITLE:"running" OR TITLE:"runners") AND (TITLE:"foot strike" OR TITLE:"step rate" OR TITLE:"stride" OR TITLE:"Vaporfly" OR TITLE:"carbon" OR TITLE:"midsole" OR TITLE:"stiffness") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("blessures", '(TITLE:"running-related injuries" OR TITLE:"running injuries" OR TITLE:"running injury" OR TITLE:"Achilles tendinopathy") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("blessures", '(TITLE:"runners" OR TITLE:"running") AND (TITLE:"strength training" OR TITLE:"plyometric" OR TITLE:"tibial stress" OR TITLE:"patellofemoral" OR TITLE:"iliotibial" OR TITLE:"plantar fasciitis" OR TITLE:"stress fracture") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("nutrition", '(TITLE:"marathon" OR TITLE:"runners" OR TITLE:"running" OR TITLE:"ultramarathon") AND (TITLE:"carbohydrate" OR TITLE:"hydration" OR TITLE:"fluid" OR TITLE:"hyponatremia" OR TITLE:"caffeine" OR TITLE:"nutrition" OR TITLE:"glycogen" OR TITLE:"iron") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("nutrition", '(TITLE:"marathon" OR TITLE:"runners" OR TITLE:"running") AND (TITLE:"heat" OR TITLE:"thermoregulation" OR TITLE:"cooling" OR TITLE:"sleep" OR TITLE:"recovery" OR TITLE:"energy deficiency") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("psycho", '(TITLE:"trail running" OR TITLE:"ultra-marathon" OR TITLE:"ultramarathon" OR TITLE:"ultra-trail" OR TITLE:"mountain running") AND OPEN_ACCESS:y AND HAS_FT:y'),
    ("psycho", '(TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon") AND (TITLE:"mental fatigue" OR TITLE:"pacing" OR TITLE:"masters" OR TITLE:"female" OR TITLE:"menstrual" OR TITLE:"psychology" OR TITLE:"motivation") AND OPEN_ACCESS:y AND HAS_FT:y'),
]

# Requêtes HAL ciblant uniquement le TITRE des thèses françaises
HAL_THESIS_QUERIES = [
    ("psycho", 'title_t:("trail running" OR "ultra-trail" OR "ultra-marathon")'),
    ("physio", 'title_t:("course à pied" OR "marathon" OR "coureurs")'),
    ("biomeca", 'title_t:("course à pied" AND ("biomécanique" OR "foulée" OR "chaussure" OR "rendement"))'),
    ("blessures", 'title_t:(("course à pied" OR "trail") AND ("blessure" OR "tendon" OR "fatigue" OR "excentrique"))'),
]

STRICT_TITLE_RE = re.compile(
    r"\b(running|runner|runners|marathon|marathons|half-marathon|ultramarathon|ultra-marathon|trail running|ultra-trail|course à pied|coureur|coureurs|achilles tendinopathy|distance running|running-related)\b",
    re.I,
)

BLACKLIST_RE = re.compile(
    r"\b(diabet|rheumatoid|parkinson|alzheimer|spinal cord|stroke|cancer|tumor|mice|mouse|rat|rats|rodent|zebrafish|knockout|tenomodulin|exoskeleton|soccer|football|basketball|rugby|tennis|swimming|soil|microbial|nanotube|carbon dioxide|carbon footprint|carbon neutrality|climate|tomato|hospital|neglected tropical|polycystic|osteoarthritis|vin|paysag|infraction|dépression|élastomère|walking cadence|robot-assisted|escherichia|battery|solar|catalyst|polymer|gene|protein expression|in vitro)\b",
    re.I,
)


def is_running_relevant(title: str, abstract: str = "") -> bool:
    if not title or not STRICT_TITLE_RE.search(title):
        return False
    if BLACKLIST_RE.search(title):
        return False
    if re.search(r"\b(mice|mouse|rats|rodents|in vitro|knockout)\b", abstract[:600], re.I):
        return False
    return True


def http_get_json(url: str, timeout: int = 25) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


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


def fetch_europe_pmc(limit_per_query: int = 12) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for domain, query in EPMC_QUERIES:
        params = urllib.parse.urlencode({
            "query": query,
            "resultType": "core",
            "pageSize": str(limit_per_query),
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
            abstract = clean_ws(re.sub(r"<[^>]+>", " ", art.get("abstractText") or ""))
            if not title or not pmcid or len(abstract) < 80:
                continue
            if not is_running_relevant(title, abstract):
                continue

            authors = clean_ws(art.get("authorString") or "Auteurs non renseignés")
            year = int(art.get("pubYear") or datetime.now().year)
            journal = clean_ws((art.get("journalInfo") or {}).get("journal", {}).get("title") or art.get("journalTitle") or "Europe PMC")
            doi = (art.get("doi") or "").strip()
            citations = int(art.get("citedByCount") or 0)
            ref_type, evidence = infer_type_and_evidence(title)

            results.append({
                "id": f"pmc-{pmcid.lower()}",
                "pmcid": pmcid,
                "title": title,
                "authors": authors,
                "year": year,
                "journal": journal,
                "doi": doi or pmcid,
                "url": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/",
                "pdfUrl": f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf",
                "openAccess": True,
                "domain": domain,
                "type": ref_type,
                "evidence": evidence,
                "metric": f"Étude complète Open Access · {citations} citations · {pmcid}",
                "summary": abstract,
                "takeaways": [],
                "limits": "",
                "tags": ["open access", "texte intégral", "PDF", str(year)],
            })
        time.sleep(0.2)
    return results


def fetch_hal_theses(limit_per_query: int = 5) -> list[dict[str, Any]]:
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
            abstracts = doc.get("abstract_s") or []
            abstract = clean_ws(abstracts[0] if isinstance(abstracts, list) and abstracts else str(abstracts))
            if not hal_id or not title or not pdf_url:
                continue
            if not is_running_relevant(title, abstract):
                continue

            authors_raw = doc.get("authFullName_s") or []
            authors = ", ".join(authors_raw[:4]) if isinstance(authors_raw, list) else str(authors_raw)
            year = int(doc.get("producedDateY_i") or datetime.now().year)
            insts = doc.get("authorityInstitution_s") or []
            inst = insts[0] if isinstance(insts, list) and insts else "Université française"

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
                "summary": abstract or "Thèse de doctorat complète disponible en PDF intégral sur HAL/TEL.",
                "takeaways": [],
                "limits": "",
                "tags": ["thèse française", "PDF intégral", "HAL", str(year)],
            })
        time.sleep(0.2)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-alimentation strictement filtrée course à pied")
    parser.add_argument("--limit", type=int, default=12, help="Nombre max d'études par requête Europe PMC")
    parser.add_argument("--max-new", type=int, default=80, help="Plafond de nouvelles études ajoutées")
    parser.add_argument("--auto-publish", action="store_true", help="Publier directement dans data/references.json")
    args = parser.parse_args()

    existing_refs = load_json(REFS_PATH, [])
    known_ids = {r["id"] for r in existing_refs}
    known_dois = {r.get("doi", "").lower() for r in existing_refs if r.get("doi")}
    known_titles = {r.get("title", "").lower().strip() for r in existing_refs}

    candidates = fetch_europe_pmc(limit_per_query=args.limit) + fetch_hal_theses(limit_per_query=5)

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
        print("Aucune nouvelle étude 100 % running à ajouter aujourd'hui.")
        return

    updated = existing_refs + added
    save_json(REFS_PATH, updated)
    print(f"Auto-alimentation 100 % running réussie : +{len(added)} étude(s) ajoutée(s) (total : {len(updated)}).")


if __name__ == "__main__":
    main()
