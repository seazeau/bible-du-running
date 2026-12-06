#!/usr/bin/env python3
"""
Auto-alimentation massive, équilibrée et STRICTEMENT FILTRÉE COURSE À PIED
en vraies études complètes Open Access (Europe PMC) & thèses françaises PDF (HAL/TEL).

Couvre 25 sous-thématiques clés du running (dont double seuil / méthode norvégienne,
durabilité, chaussures carbone, blessures, nutrition/glucides, chaleur, sommeil, REDs,
trail/ultra, psychologie, femmes, masters) avec équilibrage round-robin entre les 5 domaines.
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
USER_AGENT = "LaBibleDuRunning/6.0 (StrictRunningOpenAccess; https://github.com/seazeau/bible-du-running)"

# 25 requêtes hyper-ciblées (5 par domaine), toutes exigeant un mot-clé running dans le TITRE ou contexte strict
EPMC_QUERIES: list[tuple[str, str, str]] = [
    # === 1. PHYSIOLOGIE & ENTRAÎNEMENT ===
    ("physio", '(TITLE:"threshold" OR TITLE:"double threshold" OR TITLE:"Norwegian" OR TITLE:"lactate-guided" OR TITLE:"tempo") AND ("runners" OR "running" OR "endurance") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("physio", '(TITLE:"polarized" OR TITLE:"pyramidal" OR TITLE:"training intensity distribution" OR TITLE:"interval training") AND (TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon" OR TITLE:"endurance") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("physio", '(TITLE:"running economy" OR TITLE:"critical speed" OR TITLE:"physiological resilience" OR TITLE:"durability") AND ("runners" OR "running" OR "marathon") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("physio", '(TITLE:"marathon" OR TITLE:"half-marathon" OR TITLE:"distance runners") AND (TITLE:"training" OR TITLE:"VO2max" OR TITLE:"tapering" OR TITLE:"altitude" OR TITLE:"hypoxia" OR TITLE:"periodization") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("physio", '(TITLE:"endurance running" OR TITLE:"distance running" OR TITLE:"marathon performance") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),

    # === 2. BIOMÉCANIQUE & MATÉRIEL ===
    ("biomeca", '(TITLE:"running shoes" OR TITLE:"running footwear" OR TITLE:"Vaporfly" OR TITLE:"Alphafly" OR TITLE:"advanced footwear technology") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("biomeca", '(TITLE:"running" OR TITLE:"runners") AND (TITLE:"carbon" OR TITLE:"bending stiffness" OR TITLE:"midsole" OR TITLE:"cushioning" OR TITLE:"shoe mass") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("biomeca", '(TITLE:"running" OR TITLE:"runners") AND (TITLE:"step rate" OR TITLE:"cadence" OR TITLE:"stride" OR TITLE:"foot strike" OR TITLE:"barefoot") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("biomeca", '(TITLE:"running biomechanics" OR TITLE:"running gait" OR TITLE:"running kinematics" OR TITLE:"downhill running" OR TITLE:"uphill running") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("biomeca", '(TITLE:"running" OR TITLE:"runners") AND (TITLE:"leg stiffness" OR TITLE:"ground reaction force" OR TITLE:"tibial" OR TITLE:"orthoses" OR TITLE:"insoles") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),

    # === 3. BLESSURES & RENFORCEMENT ===
    ("blessures", '(TITLE:"running-related injuries" OR TITLE:"running injuries" OR TITLE:"running injury") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("blessures", '(TITLE:"Achilles tendinopathy" OR TITLE:"patellofemoral" OR TITLE:"iliotibial band" OR TITLE:"plantar fasciitis" OR TITLE:"medial tibial stress") AND ("runners" OR "running") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("blessures", '(TITLE:"stress fracture" OR TITLE:"bone stress injury" OR TITLE:"hamstring" OR TITLE:"calf") AND (TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("blessures", '(TITLE:"strength training" OR TITLE:"resistance training" OR TITLE:"plyometric" OR TITLE:"heavy slow resistance") AND (TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("blessures", '(TITLE:"training load" OR TITLE:"workload" OR TITLE:"return to running" OR TITLE:"injury prevention") AND (TITLE:"runners" OR TITLE:"running") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),

    # === 4. NUTRITION & RÉCUPÉRATION ===
    ("nutrition", '(TITLE:"carbohydrate" OR TITLE:"carbohydrates" OR TITLE:"glycogen" OR TITLE:"hydrogel" OR TITLE:"gut" OR TITLE:"gastrointestinal") AND ("runners" OR "running" OR "marathon" OR "ultramarathon") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("nutrition", '(TITLE:"hydration" OR TITLE:"dehydration" OR TITLE:"fluid" OR TITLE:"hyponatremia" OR TITLE:"electrolyte" OR TITLE:"sodium") AND (TITLE:"marathon" OR TITLE:"runners" OR TITLE:"running" OR TITLE:"ultramarathon") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("nutrition", '(TITLE:"caffeine" OR TITLE:"nitrate" OR TITLE:"beetroot" OR TITLE:"bicarbonate" OR TITLE:"iron" OR TITLE:"ferritin" OR TITLE:"protein") AND (TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("nutrition", '(TITLE:"heat" OR TITLE:"thermoregulation" OR TITLE:"cooling" OR TITLE:"cold water immersion" OR TITLE:"cryotherapy") AND (TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("nutrition", '(TITLE:"sleep" OR TITLE:"recovery" OR TITLE:"relative energy deficiency" OR TITLE:"RED-S" OR TITLE:"REDs" OR TITLE:"energy availability") AND (TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon" OR TITLE:"endurance") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),

    # === 5. TRAIL, MENTAL & PROFILS SPÉCIFIQUES ===
    ("psycho", '(TITLE:"trail running" OR TITLE:"ultra-trail" OR TITLE:"mountain running" OR TITLE:"skyrunning") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("psycho", '(TITLE:"ultra-marathon" OR TITLE:"ultramarathon" OR TITLE:"ultra-endurance") AND (TITLE:"running" OR TITLE:"runners" OR TITLE:"fatigue" OR TITLE:"pacing" OR TITLE:"performance") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("psycho", '(TITLE:"mental fatigue" OR TITLE:"pacing" OR TITLE:"self-talk" OR TITLE:"perceived exertion" OR TITLE:"psychology" OR TITLE:"motivation") AND (TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
    ("psycho", '(TITLE:"female runners" OR TITLE:"women runners" OR TITLE:"menstrual cycle" OR TITLE:"pregnancy" OR TITLE:"postpartum") AND ("runners" OR "running" OR "marathon") AND OPEN_ACCESS:y AND HAS_FT:y', "P_PDATE_D desc"),
    ("psycho", '(TITLE:"masters" OR TITLE:"master" OR TITLE:"aging" OR TITLE:"older runners" OR TITLE:"youth runners") AND (TITLE:"runners" OR TITLE:"running" OR TITLE:"marathon") AND OPEN_ACCESS:y AND HAS_FT:y', "CITED desc"),
]

HAL_THESIS_QUERIES = [
    ("psycho", 'title_t:("trail running" OR "ultra-trail" OR "ultra-marathon")'),
    ("physio", 'title_t:("course à pied" OR "marathon" OR "coureurs" OR "endurance")'),
    ("biomeca", 'title_t:("course à pied" AND ("biomécanique" OR "foulée" OR "chaussure" OR "rendement"))'),
    ("blessures", 'title_t:(("course à pied" OR "trail") AND ("blessure" OR "tendon" OR "fatigue" OR "excentrique"))'),
    ("nutrition", 'title_t:(("course à pied" OR "marathon" OR "trail") AND ("nutrition" OR "hydratation" OR "chaleur" OR "sommeil"))'),
]

STRICT_TITLE_RE = re.compile(
    r"\b(running|runner|runners|marathon|marathons|half-marathon|ultramarathon|ultra-marathon|ultra-endurance|trail running|ultra-trail|mountain running|course à pied|coureur|coureurs|achilles tendinopathy|distance running|running-related|vaporfly|alphafly|double threshold|lactate-guided|endurance athletes|endurance exercise|endurance performance)\b",
    re.I,
)

BLACKLIST_RE = re.compile(
    r"\b(diabet|rheumatoid|parkinson|alzheimer|spinal cord|stroke|cancer|tumor|mice|mouse|rat|rats|rodent|zebrafish|knockout|tenomodulin|exoskeleton|soccer|football|basketball|rugby|tennis|swimming|cyclists only|soil|microbial|nanotube|carbon dioxide|carbon footprint|carbon neutrality|climate|tomato|hospital|neglected tropical|polycystic|osteoarthritis|vin|paysag|infraction|dépression|élastomère|walking cadence|robot-assisted|escherichia|battery|solar|catalyst|polymer|gene expression|in vitro|amputee|prosthe|wheelchair|equine|horse|dog|canine|avian|bird|fish)\b",
    re.I,
)


def is_running_relevant(title: str, abstract: str = "") -> bool:
    if not title or not STRICT_TITLE_RE.search(title):
        return False
    if BLACKLIST_RE.search(title):
        return False
    if re.search(r"\b(mice|mouse|rats|rodents|in vitro|knockout|equine|horses)\b", abstract[:600], re.I):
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
    if "meta-analysis" in t or "systematic review" in t or "umbrella review" in t:
        return "Méta-analyse / Revue", "A"
    if "review" in t:
        return "Méta-analyse / Revue", "B"
    return "Article scientifique", "B"


def fetch_europe_pmc_by_domain(limit_per_query: int = 16) -> dict[str, list[dict[str, Any]]]:
    buckets: dict[str, list[dict[str, Any]]] = {d: [] for d in ("physio", "biomeca", "blessures", "nutrition", "psycho")}
    for domain, query, sort_mode in EPMC_QUERIES:
        params = urllib.parse.urlencode({
            "query": query,
            "resultType": "core",
            "pageSize": str(limit_per_query),
            "sort": sort_mode,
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

            buckets[domain].append({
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
        time.sleep(0.15)
    return buckets


def fetch_hal_theses_by_domain(limit_per_query: int = 8) -> dict[str, list[dict[str, Any]]]:
    buckets: dict[str, list[dict[str, Any]]] = {d: [] for d in ("physio", "biomeca", "blessures", "nutrition", "psycho")}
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

            buckets[domain].append({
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
        time.sleep(0.15)
    return buckets


def interleave_buckets(buckets: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Entrelace les 5 domaines en round-robin pour une croissance parfaitement équilibrée."""
    order = ["nutrition", "psycho", "physio", "biomeca", "blessures"]
    out: list[dict[str, Any]] = []
    max_len = max((len(buckets[k]) for k in order), default=0)
    for i in range(max_len):
        for k in order:
            if i < len(buckets[k]):
                out.append(buckets[k][i])
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-alimentation massive & équilibrée 100 % running")
    parser.add_argument("--limit", type=int, default=16, help="Nombre max d'études par requête Europe PMC")
    parser.add_argument("--max-new", type=int, default=300, help="Plafond de nouvelles études ajoutées")
    parser.add_argument("--auto-publish", action="store_true", help="Publier directement dans data/references.json")
    args = parser.parse_args()

    existing_refs = load_json(REFS_PATH, [])
    known_ids = {r["id"] for r in existing_refs}
    known_dois = {r.get("doi", "").lower() for r in existing_refs if r.get("doi")}
    known_titles = {r.get("title", "").lower().strip() for r in existing_refs}

    epmc_buckets = fetch_europe_pmc_by_domain(limit_per_query=args.limit)
    hal_buckets = fetch_hal_theses_by_domain(limit_per_query=8)
    for k in epmc_buckets:
        epmc_buckets[k].extend(hal_buckets[k])

    candidates = interleave_buckets(epmc_buckets)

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
    print(f"Auto-alimentation équilibrée réussie : +{len(added)} étude(s) ajoutée(s) (total : {len(updated)}).")


if __name__ == "__main__":
    main()
