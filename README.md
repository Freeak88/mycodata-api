# MycoData Explorer API

Structured evidence API for fungal bioremediation research.

Serves pre-aggregated **Evidence Summaries**, **Papers**, and **Research Gaps** extracted from peer-reviewed literature.

## Quick Start

```bash
pip install -r requirements.txt
python api_v3.py
```

Server runs on `http://localhost:8095`

## API Endpoints

| Endpoint | Description |
|---|---|
| `GET /api/v3/stats` | Global statistics |
| `GET /api/v3/evidence` | Search evidence summaries with filters |
| `GET /api/v3/evidence/{id}` | Full detail + source papers |
| `GET /api/v3/evidence/{id}/observations` | Individual observations |
| `GET /api/v3/compare?ids=a,b,c` | Compare 2-5 summaries |
| `GET /api/v3/gaps` | Search research gaps |
| `GET /api/v3/gaps/heatmap` | Heatmap data (genus × contaminant) |
| `GET /api/v3/filters` | Available filter options |
| `GET /api/v3/species` | Species listing with counts |

## Data Pipeline

Run `python scripts/build_evidence_summaries.py` to regenerate the JSON files from source CSVs.

## Data Model

**EvidenceSummary** — Synthesized evidence for a species + contaminant + matrix combination.
- Efficiency range, paper count, observation count, evidence level
- Experimental conditions range (pH, temperature, time, concentration)
- Taxonomic validation, warnings, source paper IDs

**ResearchGap** — Combinations without direct evidence but with nearby signals.

## Dataset

Built from 28,496 GROBID-extracted records spanning 2,210 papers across 5 contaminant categories.

## License

MIT
