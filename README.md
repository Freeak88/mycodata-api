# MycoData API

**REST API for fungal bioremediation evidence** — part of the [Funga](https://funga.com.ar) research ecosystem.

Serves structured data from the [MycoData](https://github.com/Freeak88/MycoData) ML model: papers, evidence summaries, pollutant–species matrices, and research gap analysis for fungal bioremediation.

Built with Flask. Powers the [MycoData Explorer](https://github.com/Freeak88/mycodata-explorer) frontend.

## Endpoints

- `GET /api/papers` — search indexed publications
- `GET /api/papers/{id}` — single paper with evidence summary
- `GET /api/species` — fungal species with remediation profiles
- `GET /api/pollutants` — pollutant categories and removal data
- `GET /api/gaps` — underexplored research combinations

## Links

- [Funga — Micología aplicada al bienestar](https://funga.com.ar)
- [MycoData ML Model](https://github.com/Freeak88/MycoData)
- [MycoData Explorer](https://github.com/Freeak88/mycodata-explorer)

## License

MIT
