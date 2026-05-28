#!/usr/bin/env python3
"""
build_evidence_summaries.py — v3 (streaming, no full-merge)
Builds EvidenceSummaries from GROBID raw + GBIF lookup from validated.
"""

import pandas as pd
import numpy as np
import json
from pathlib import Path
from collections import defaultdict

BASE = Path(__file__).resolve().parent.parent
DATASET_DIR = BASE / "dataset"

def slugify(*parts):
    return "--".join(str(p).lower().replace(" ", "-") for p in parts if pd.notna(p) and str(p) not in ("nan", ""))

def safe_range(series):
    vals = series.dropna()
    if len(vals) == 0:
        return [None, None]
    return [round(float(vals.min()), 2), round(float(vals.max()), 2)]

def evidence_level(n_papers, n_obs):
    if n_papers >= 10 and n_obs >= 30:
        return "high"
    if n_papers >= 3 and n_obs >= 5:
        return "medium"
    return "low"

def main():
    print("MycoData Evidence Summary Builder v3")
    print("=" * 40)

    # ─── GBIF lookup from validated (small) ───
    print("1. Loading GBIF lookup from validated...")
    val_path = DATASET_DIR / "mycoremediation_validated.csv"
    df_val = pd.read_csv(val_path, low_memory=False)
    
    gbif = {}
    for _, r in df_val.dropna(subset=["fungal_species"]).drop_duplicates("fungal_species").iterrows():
        sp = str(r["fungal_species"]).lower().strip()
        canon = str(r.get("canonical_species", r["fungal_species"])) if pd.notna(r.get("canonical_species")) else str(r["fungal_species"])
        gbif[sp] = {
            "canonical": canon,
            "phylum": str(r.get("gbif_phylum", "")) if pd.notna(r.get("gbif_phylum")) else None,
            "genus": str(r.get("gbif_genus", "")) if pd.notna(r.get("gbif_genus")) else None,
            "status": str(r.get("gbif_status", "")) if pd.notna(r.get("gbif_status")) else None,
        }
    print(f"   {len(gbif)} species in GBIF lookup")

    # ─── Process GROBID in chunks ───
    print("\n2. Processing GROBID raw (chunked)...")
    grobid_path = DATASET_DIR / "mycoremediation_grobid_raw.csv"
    
    # First pass: just filter rows with removal_percentage
    df = pd.read_csv(grobid_path, low_memory=False)
    print(f"   Total GROBID: {len(df)} rows")
    
    df = df[df["removal_percentage"].notna()].copy()
    print(f"   With removal data: {len(df)} rows")
    
    # Resolve species
    def resolve_species(raw):
        if pd.isna(raw):
            return "Unknown"
        key = str(raw).lower().strip()
        return gbif.get(key, {}).get("canonical", str(raw))
    
    def get_taxon(raw, field):
        if pd.isna(raw):
            return None
        key = str(raw).lower().strip()
        return gbif.get(key, {}).get(field)
    
    df["species_canonical"] = df["fungal_species"].apply(resolve_species)
    df["contaminant_key"] = df["contaminant_name"].fillna(df["contaminant_type"])
    
    # Infer matrix
    def infer_matrix(row):
        unit = str(row.get("concentration_unit", "")).lower()
        if "mg/kg" in unit or "g/kg" in unit:
            return "soil"
        if "mg/l" in unit or "g/l" in unit or "ppm" in unit or "/l" in unit:
            return "liquid"
        return "not_specified"
    
    df["matrix"] = df.apply(infer_matrix, axis=1)
    
    # ─── Group ───
    print("\n3. Aggregating evidence summaries...")
    grouped = df.groupby(["species_canonical", "contaminant_key", "matrix"])
    
    summaries = []
    for (species, contaminant, matrix), group in grouped:
        paper_ids = group["paper_id"].dropna().unique().tolist()
        n_papers = len(paper_ids)
        n_obs = len(group)
        removal = group["removal_percentage"]
        
        # Taxonomy from first species name
        raw_sp = group["fungal_species"].dropna().iloc[0] if len(group["fungal_species"].dropna()) > 0 else species
        phylum = get_taxon(raw_sp, "phylum")
        genus = get_taxon(raw_sp, "genus")
        tax_status = get_taxon(raw_sp, "status")
        
        # Synonyms
        reported = group["fungal_species"].dropna().astype(str).unique()
        synonyms = sorted({s for s in reported if s.lower().strip() != species.lower().strip()})[:5]
        
        contam_cat = group["contaminant_type"].mode().iloc[0] if len(group["contaminant_type"].dropna().mode()) > 0 else "not_specified"
        
        warnings = []
        if len(removal) > 1 and removal.std() > 25:
            warnings.append("High variability in reported efficiencies.")
        if matrix == "not_specified":
            warnings.append("Matrix inferred from contextual data.")
        
        summaries.append({
            "id": slugify(species, contaminant, matrix),
            "species": {
                "canonical": species,
                "synonyms": synonyms,
                "phylum": phylum,
                "genus": genus,
                "taxonomic_status": tax_status or "pending",
            },
            "contaminant": {
                "name": contaminant,
                "category": contam_cat,
            },
            "matrix": matrix,
            "efficiency": {
                "min": round(float(removal.min()), 1),
                "median": round(float(removal.median()), 1),
                "max": round(float(removal.max()), 1),
                "mean": round(float(removal.mean()), 1),
                "std": round(float(removal.std()), 1) if len(removal) > 1 else None,
            },
            "evidence": {
                "paper_count": n_papers,
                "observation_count": n_obs,
                "level": evidence_level(n_papers, n_obs),
            },
            "conditions": {
                "ph_range": safe_range(group["ph"]),
                "temp_range": safe_range(group["temperature_c"]),
                "time_range": safe_range(group["treatment_time_days"]),
                "concentration_range": safe_range(group["initial_concentration"]),
            },
            "extraction_quality": "mixed",
            "warnings": warnings,
            "has_prediction": False,
            "paper_ids": paper_ids,
        })
    
    levels = defaultdict(int)
    for s in summaries:
        levels[s["evidence"]["level"]] += 1
    print(f"   {len(summaries)} summaries: {dict(levels)}")
    
    # ─── Papers ───
    print("\n4. Papers index...")
    papers = []
    for pid, g in df.groupby("paper_id"):
        if pd.isna(pid):
            continue
        papers.append({
            "id": pid,
            "year": int(g["paper_year"].iloc[0]) if pd.notna(g["paper_year"].iloc[0]) else None,
            "title": str(g["paper_title"].iloc[0]) if pd.notna(g["paper_title"].iloc[0]) else None,
            "doi": pid.replace("doi:", ""),
            "observation_count": len(g),
            "contaminant_types": sorted(set(g["contaminant_type"].dropna().astype(str).tolist())),
        })
    print(f"   {len(papers)} papers")
    
    # ─── Gaps ───
    print("\n5. Research gaps...")
    existing = {(s["species"]["canonical"].lower(), s["contaminant"]["name"].lower(), s["matrix"]) for s in summaries}
    
    genus_map = defaultdict(list)
    for s in summaries:
        g = s["species"]["genus"]
        if g:
            genus_map[g].append(s)
    
    species_list = sorted({s["species"]["canonical"] for s in summaries if s["species"]["genus"]})[:150]
    contam_list = sorted({s["contaminant"]["name"] for s in summaries 
                          if s["contaminant"]["name"] not in ("not_specified", "nan")})[:60]
    
    gaps = []
    for sp in species_list:
        genus = next((s["species"]["genus"] for s in summaries if s["species"]["canonical"] == sp), None)
        if not genus:
            continue
        for contam in contam_list:
            for mx in ["soil", "liquid"]:
                if (sp.lower(), contam.lower(), mx) not in existing:
                    nearby_g = [s for s in genus_map.get(genus, []) 
                               if s["contaminant"]["name"].lower() == contam.lower()][:2]
                    nearby_c = [s for s in summaries 
                               if s["species"]["genus"] != genus and s["contaminant"]["name"].lower() == contam.lower()][:2]
                    if nearby_g or nearby_c:
                        gaps.append({
                            "id": f"gap-{slugify(sp, contam, mx)}",
                            "species": {"canonical": sp, "genus": genus},
                            "contaminant": {"name": contam, "category": nearby_c[0]["contaminant"]["category"] if nearby_c else "unknown"},
                            "matrix": mx,
                            "gap_type": "no_evidence",
                            "nearby_evidence_ids": [s["id"] for s in (nearby_g + nearby_c)[:4]],
                            "research_value": "high" if (nearby_g and nearby_c) else "medium",
                        })
    print(f"   {len(gaps)} gaps")
    
    # ─── Save ───
    print("\n6. Saving...")
    for name, data in [("evidence_summaries", summaries), ("papers_index", papers), ("research_gaps", gaps)]:
        out = DATASET_DIR / f"{name}.json"
        with open(out, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        size = out.stat().st_size / 1024
        print(f"   {name}.json ({size:.0f} KB)")
    
    with open(DATASET_DIR / "build_report.json", "w") as f:
        json.dump({
            "summaries": len(summaries),
            "papers": len(papers),
            "gaps": len(gaps),
            "levels": dict(levels),
        }, f, indent=2)
    
    print(f"\n✓ {len(summaries)} summaries · {len(papers)} papers · {len(gaps)} gaps")

if __name__ == "__main__":
    main()
