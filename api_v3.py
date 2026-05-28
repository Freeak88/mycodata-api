#!/usr/bin/env python3
"""
MycoData Explorer API v3
Serves evidence summaries, papers, and research gaps from pre-built JSON.
"""

from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import json
from typing import Optional

BASE = Path(__file__).resolve().parent
DATASET = BASE / "dataset"

app = FastAPI(
    title="MycoData Explorer API",
    version="3.0.0",
    description="Structured evidence for fungal bioremediation",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Data loading ───

def load_json(name):
    p = DATASET / f"{name}.json"
    if not p.exists():
        raise FileNotFoundError(f"{p} not found. Run build_evidence_summaries.py first.")
    with open(p) as f:
        return json.load(f)

_cache = {}

def get_data(name):
    if name not in _cache:
        _cache[name] = load_json(name)
    return _cache[name]

def get_summaries():
    return get_data("evidence_summaries")

def get_papers_index():
    return get_data("papers_index")

def get_gaps():
    return get_data("research_gaps")

# ─── Endpoints ───

@app.get("/api/v3/stats")
def stats():
    """Global statistics."""
    summaries = get_summaries()
    papers = get_papers_index()
    gaps = get_gaps()
    
    levels = {}
    categories = {}
    matrices = {}
    for s in summaries:
        lv = s["evidence"]["level"]
        levels[lv] = levels.get(lv, 0) + 1
        cat = s["contaminant"]["category"]
        categories[cat] = categories.get(cat, 0) + 1
        mx = s["matrix"]
        matrices[mx] = matrices.get(mx, 0) + 1
    
    species = {s["species"]["canonical"] for s in summaries if s["species"]["canonical"]}
    
    return {
        "total_summaries": len(summaries),
        "total_papers": len(papers),
        "total_gaps": len(gaps),
        "unique_species": len(species),
        "evidence_levels": levels,
        "contaminant_categories": categories,
        "matrices": matrices,
    }


@app.get("/api/v3/evidence")
def search_evidence(
    q: Optional[str] = Query(None, description="Free-text search (species, contaminant, matrix)"),
    species: Optional[str] = Query(None),
    contaminant: Optional[str] = Query(None),
    matrix: Optional[str] = Query(None),
    category: Optional[str] = Query(None, description="Contaminant category: heavy_metals, hydrocarbons, dyes, pharmaceuticals, pesticides"),
    level: Optional[str] = Query(None, description="Evidence level: high, medium, low"),
    phylum: Optional[str] = Query(None),
    genus: Optional[str] = Query(None),
    min_efficiency: Optional[float] = Query(None),
    max_efficiency: Optional[float] = Query(None),
    min_papers: Optional[int] = Query(None),
    sort: str = Query("evidence", description="Sort: evidence, efficiency, species"),
    order: str = Query("desc", description="asc or desc"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Search evidence summaries with filters."""
    summaries = get_summaries()
    
    # Apply filters
    results = summaries
    
    if q:
        ql = q.lower()
        results = [s for s in results if (
            ql in s["species"]["canonical"].lower() or
            ql in s["contaminant"]["name"].lower() or
            ql in s["contaminant"]["category"].lower() or
            ql in s["matrix"].lower() or
            any(ql in syn.lower() for syn in s["species"].get("synonyms", []))
        )]
    
    if species:
        sl = species.lower()
        results = [s for s in results if sl in s["species"]["canonical"].lower()]
    
    if contaminant:
        cl = contaminant.lower()
        results = [s for s in results if cl in s["contaminant"]["name"].lower()]
    
    if matrix:
        results = [s for s in results if s["matrix"] == matrix]
    
    if category:
        results = [s for s in results if s["contaminant"]["category"] == category]
    
    if level:
        results = [s for s in results if s["evidence"]["level"] == level]
    
    if phylum:
        results = [s for s in results if s["species"].get("phylum", "").lower() == phylum.lower()]
    
    if genus:
        results = [s for s in results if s["species"].get("genus", "").lower() == genus.lower()]
    
    if min_efficiency is not None:
        results = [s for s in results if s["efficiency"]["median"] is not None and s["efficiency"]["median"] >= min_efficiency]
    
    if max_efficiency is not None:
        results = [s for s in results if s["efficiency"]["median"] is not None and s["efficiency"]["median"] <= max_efficiency]
    
    if min_papers is not None:
        results = [s for s in results if s["evidence"]["paper_count"] >= min_papers]
    
    # Sort
    sort_key_map = {
        "evidence": lambda s: ({"high": 3, "medium": 2, "low": 1}.get(s["evidence"]["level"], 0), s["evidence"]["paper_count"]),
        "efficiency": lambda s: s["efficiency"].get("median", 0) or 0,
        "species": lambda s: s["species"]["canonical"].lower(),
    }
    sort_fn = sort_key_map.get(sort, sort_key_map["evidence"])
    reverse = order == "desc"
    results.sort(key=sort_fn, reverse=reverse)
    
    total = len(results)
    page = results[offset:offset + limit]
    
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "results": page,
    }


@app.get("/api/v3/evidence/{summary_id}")
def get_evidence_detail(summary_id: str):
    """Full detail for one evidence summary, including source papers."""
    summaries = get_summaries()
    
    summary = next((s for s in summaries if s["id"] == summary_id), None)
    if not summary:
        raise HTTPException(404, f"Evidence summary '{summary_id}' not found")
    
    # Enrich with paper details
    papers_idx = get_papers_index()
    paper_lookup = {p["id"]: p for p in papers_idx}
    
    enriched_papers = []
    for pid in summary.get("paper_ids", []):
        p = paper_lookup.get(pid)
        if p:
            enriched_papers.append(p)
    
    return {
        **summary,
        "papers": enriched_papers,
    }


@app.get("/api/v3/evidence/{summary_id}/observations")
def get_observations(summary_id: str):
    """Observations for one evidence summary (from raw CSV)."""
    # This would ideally be pre-indexed; for now return summary info
    summaries = get_summaries()
    summary = next((s for s in summaries if s["id"] == summary_id), None)
    if not summary:
        raise HTTPException(404, f"Evidence summary '{summary_id}' not found")
    
    # Load observations filtered by paper_ids
    import pandas as pd
    grobid_path = DATASET / "mycoremediation_grobid_raw.csv"
    if not grobid_path.exists():
        raise HTTPException(500, "Source dataset not available")
    
    df = pd.read_csv(grobid_path, low_memory=False)
    paper_ids = summary["paper_ids"]
    df_filtered = df[df["paper_id"].isin(paper_ids)]
    
    observations = []
    for idx, row in df_filtered.iterrows():
        obs = {
            "id": f"obs-{idx}",
            "paper_id": str(row.get("paper_id", "")),
            "species_as_reported": str(row.get("fungal_species", "")),
            "removal_percentage": float(row["removal_percentage"]) if pd.notna(row.get("removal_percentage")) else None,
            "conditions": {
                "ph": float(row["ph"]) if pd.notna(row.get("ph")) else None,
                "temperature_c": float(row["temperature_c"]) if pd.notna(row.get("temperature_c")) else None,
                "treatment_time_days": float(row["treatment_time_days"]) if pd.notna(row.get("treatment_time_days")) else None,
                "initial_concentration": float(row["initial_concentration"]) if pd.notna(row.get("initial_concentration")) else None,
                "concentration_unit": str(row.get("concentration_unit", "")),
            },
            "extraction_confidence": str(row.get("extraction_confidence", "medium")),
        }
        observations.append(obs)
    
    return {
        "summary_id": summary_id,
        "total": len(observations),
        "observations": observations,
    }


@app.get("/api/v3/compare")
def compare_evidence(
    ids: str = Query(..., description="Comma-separated summary IDs (2-5)"),
):
    """Compare 2-5 evidence summaries side by side."""
    id_list = [i.strip() for i in ids.split(",")]
    if len(id_list) < 2 or len(id_list) > 5:
        raise HTTPException(400, "Provide 2-5 summary IDs")
    
    summaries = get_summaries()
    lookup = {s["id"]: s for s in summaries}
    
    selected = []
    for sid in id_list:
        if sid not in lookup:
            raise HTTPException(404, f"Summary '{sid}' not found")
        selected.append(lookup[sid])
    
    return {
        "summaries": selected,
    }


@app.get("/api/v3/gaps")
def search_gaps(
    species: Optional[str] = Query(None),
    contaminant: Optional[str] = Query(None),
    matrix: Optional[str] = Query(None),
    research_value: Optional[str] = Query(None, description="high or medium"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Search research gaps."""
    gaps = get_gaps()
    
    if species:
        sl = species.lower()
        gaps = [g for g in gaps if sl in g["species"]["canonical"].lower()]
    if contaminant:
        cl = contaminant.lower()
        gaps = [g for g in gaps if cl in g["contaminant"]["name"].lower()]
    if matrix:
        gaps = [g for g in gaps if g["matrix"] == matrix]
    if research_value:
        gaps = [g for g in gaps if g["research_value"] == research_value]
    
    total = len(gaps)
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "results": gaps[offset:offset + limit],
    }


@app.get("/api/v3/gaps/heatmap")
def gap_heatmap():
    """Aggregated gap data for heatmap visualization."""
    gaps = get_gaps()
    summaries = get_summaries()
    
    # Build genus × contaminant_category matrix
    genus_contam = {}
    for g in gaps:
        genus = g["species"].get("genus", "Unknown")
        cat = g["contaminant"].get("category", "unknown")
        key = (genus, cat)
        genus_contam[key] = genus_contam.get(key, 0) + 1
    
    # Add existing evidence density
    for s in summaries:
        genus = s["species"].get("genus", "Unknown")
        cat = s["contaminant"].get("category", "unknown")
        key = (genus, cat)
        # Don't overwrite gap counts
    
    # Format for heatmap
    all_genera = sorted({g["species"].get("genus") for g in gaps if g["species"].get("genus")})
    all_cats = sorted({g["contaminant"].get("category") for g in gaps if g["contaminant"].get("category")})
    
    cells = []
    for genus in all_genera[:30]:  # Limit for readability
        for cat in all_cats:
            count = genus_contam.get((genus, cat), 0)
            if count > 0:
                cells.append({
                    "genus": genus,
                    "category": cat,
                    "gap_count": count,
                    "type": "gap",
                })
    
    return {
        "genera": all_genera[:30],
        "categories": all_cats,
        "cells": cells,
    }


@app.get("/api/v3/filters")
def get_filter_options():
    """Available filter values for the UI."""
    summaries = get_summaries()
    
    categories = sorted({s["contaminant"]["category"] for s in summaries})
    matrices = sorted({s["matrix"] for s in summaries})
    phyla = sorted({s["species"]["phylum"] for s in summaries if s["species"].get("phylum")})
    genera = sorted({s["species"]["genus"] for s in summaries if s["species"].get("genus")})[:100]
    contaminants = sorted({s["contaminant"]["name"] for s in summaries if s["contaminant"]["name"] not in ("not_specified", "nan")})[:100]
    
    return {
        "contaminant_categories": categories,
        "matrices": matrices,
        "phyla": phyla,
        "genera": genera,
        "contaminants": contaminants,
        "evidence_levels": ["high", "medium", "low"],
    }


@app.get("/api/v3/species")
def list_species(
    q: Optional[str] = Query(None),
    genus: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
):
    """List species with evidence counts."""
    summaries = get_summaries()
    
    species_map = {}
    for s in summaries:
        sp = s["species"]["canonical"]
        if sp not in species_map:
            species_map[sp] = {
                "canonical": sp,
                "genus": s["species"].get("genus"),
                "phylum": s["species"].get("phylum"),
                "summary_count": 0,
                "total_papers": 0,
                "total_observations": 0,
            }
        species_map[sp]["summary_count"] += 1
        species_map[sp]["total_papers"] += s["evidence"]["paper_count"]
        species_map[sp]["total_observations"] += s["evidence"]["observation_count"]
    
    results = list(species_map.values())
    
    if q:
        ql = q.lower()
        results = [r for r in results if ql in r["canonical"].lower()]
    if genus:
        results = [r for r in results if r.get("genus", "").lower() == genus.lower()]
    
    results.sort(key=lambda r: r["total_papers"], reverse=True)
    
    return {
        "total": len(results),
        "results": results[:limit],
    }


# ─── Run ───

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8095)
