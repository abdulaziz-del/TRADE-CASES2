# Trade Intelligence — public services module

The first section documents the historic stage-1 reviewed-document layer. Stage 2 below adds the global I-TIP export separately.

This module is additive. It neither modifies WTO disputes nor writes to the ITAD database. All artifacts under docs are public. No confidential negotiation data belongs in this module.

## Legal provenance
- GATS/SC/141 is catalogued, not extracted. WT/ACC/SAU/61/Add.2 is listed on the official 11 November 2005 General Council agenda; its original DOC could not be fetched in the development environment.
- The supplied WT/ACC/SPEC/SAU/5 (20 September 2005) explicitly identifies itself as a **draft**. No binding commitments were extracted from it.
- GATS/SC/141/Suppl.1 (14 December 2024), page 2: the two excerpts were transcribed from the user-provided public WTO document, checked against the PDF, and the official WTO result and English document link were located. The text is an additional commitment, NOT a market-access/national-treatment cell and NOT proof of any absent sector's status.
- The 12 W/120 sector categories and 4 service modes are search dimensions, not a claim of sector-by-sector coverage.
- A status of unknown is unavailable evidence; not_scheduled must be explicitly evidenced. "None" and "Unbound" require the exact source wording. Qualified entries retain the original text and scope. Horizontal restrictions must be reviewed separately. Equal labels are NOT a legal equivalence or a measure of GATS-plus openness.
- Document date is not automatically an entry-into-force date. No inference regarding national implementing legislation is made.

## Reviewed import (offline)
The source of truth is services/commitments.json. To add new evidence, prepare a JSON object in the same schema (schema_version, documents, records) with a unique document identifier and unique record identifiers, WTO member ID, exact document symbol, a verified official WTO document URL, document and verification dates, record page, scope, obligation, sector/subsector/CPC and mode if applicable, exact English source text, classification and reviewed Arabic summary.
Use the definitive schedule and any supplements, modifications and rectifications, not draft requests/offers. Manually verify every link against the precise document and every record against the cited page; technical validation does not certify factual accuracy. Do not publish extracted data until legal review. Do not use confidential data.

```sh
node services/import-reviewed.cjs reviewed.json
# After local human review only:
node services/import-reviewed.cjs reviewed.json --write
python pages/build.py docs
node tests/services-core.cjs docs
```

The default is dry-run; conflicting existing IDs are refused. The local --write operation is not a deployment. Never overwrite/correct prior evidence silently: use a new versioned ID with documented legal review and explicit supersession in a future schema. For incomplete source coverage, show unknown.

## Build / tests
Python Flask serves identical public assets to GitHub Pages. The builder copies the new assets separately; version hash is computed from JS, JSON, and CSS so existing generated dispute/ITAD content and cache versions remain unchanged.
```sh
WTO_AUTO_FETCH=0 python -m unittest discover -s tests
python pages/build.py /tmp/trade-preview
diff -qr docs /tmp/trade-preview
node tests/pages-party-search.cjs /tmp/trade-preview
node tests/saudi-watch-pages.cjs /tmp/trade-preview
node tests/itad-pages.cjs /tmp/trade-preview
node tests/services-core.cjs /tmp/trade-preview
# With Chromium and Playwright installed, start a LOCAL HTTP server then:
node tests/services-browser.cjs http://127.0.0.1:8765/docs/
```

Public comparator and mock negotiation builder do not send, persist or upload negotiation inputs.
No authentication or restricted workspaces are added; do not treat this public tool as an approved repository for Saudi negotiating positions. Production release requires full repository regression, official schedule extraction and separate explicit approval.

## Stage 2: actual official I-TIP source exports (17 December 2026)

The WTO / World Bank I-TIP portal's “All Economies, All Sectors, csv” option was used separately for GATS Commitments and MFN Exemptions. The two source CSV files are kept byte-for-byte under `data/services-itip/`; the reproducible converter `services/build_itip.py` preserves each original field into `docs/services-itip.json` with source row number, standardized W/120 code and stable member identifier. Do not edit generated assets manually.

- 9,103 commitment source rows covering 141 economy/scheduling scopes; 1,165 MFN rows covering 93 scopes; Saudi Arabia: 131 and 4 rows respectively. Rows are not a count of distinct legal commitments or exemptions. Two source rows lack a sector code and are retained as unclassified.
- European Union 25 is kept as the separate ITIP-EU25 scope; its rows are not reassigned to the current EU or to the UK. No UK/current-EU rows occur in this export. Missing records mean unavailable data.
- All source columns (including headnotes, footnotes, exact MA1–MA4/NT1–NT4, additional commitments, MFN countries, intended duration and conditions) are retained without translation or rewriting.
- The original I-TIP download is an official consolidated information source, not independent verification of each binding schedule or later rectification. The UI exposes this distinction, source date and row, and the WTO document directory. The reviewed supplement from stage 1 remains displayed separately.
- Scope-based comparison refuses to collapse multiple entries under one code or infer equivalence; it displays the original text and horizontal constraints. No automatic legal or negotiation score.

Official resources:
- https://itip-services-worldbank.wto.org/Search.aspx
- https://data.wto.org/dataset/gats
- https://itip-services-worldbank.wto.org/SearchResultsDOL.aspx
- https://www.wto.org/english/tratop_e/serv_e/itip_user_guide_e.htm

Future snapshot: download both full public exports, make a read-only change report with
`python -m services.audit_itip_update /path/to/new_commitments.csv /path/to/new_mfn.csv`.
Review changed country rows, especially Saudi scopes, source symbols and legal status, then deliberately update the pinned retrieval date and row counts in build_itip.py and the exact CSV files. Rebuild locally and run the full test suite. Do not schedule automatic publication.

Stage 2 tests: `node tests/services-itip.cjs docs`, `python -m unittest discover -s tests`, and local Chromium tests on Flask and static Pages. Core test expectations for the new identity were updated without removing ITAD preservation checks.
