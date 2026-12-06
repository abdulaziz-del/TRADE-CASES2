# WTO dispute-party audit

Verified on **2026-12-06** against the WTO's English dispute-search index and all 646 linked case pages, DS1–DS646. The scraper matches the requested number to the page title and page-specific JavaScript identifier, then reads the actual Key facts record used by that page. It validates the WTO's full index against the last dataset and checks every member code against the registry. The search and deployment checks use the published site structure under `/TRADE-CASES2/`. [Official WTO dispute search](https://www.wto.org/english/tratop_e/dispu_e/find_dispu_cases_e.htm)

| Measure | Disputes |
| --- | ---: |
| Audited | 646 |
| Fully verified for the four core party fields | 645 |
| Complainants corrected or standardized | 378 |
| Respondents corrected or standardized | 477 |
| Third-party display lists corrected or standardized | 377 |
| Official case links corrected | 0 |
| Unresolved records | 1 |

Correction totals count affected disputes, one per category, versus the previous checked-in dataset. Categories can overlap. All 646 canonical English case URLs responded and matched their dispute numbers. The importer consolidated 84 duplicate role entries, including repetitions across documented compliance rounds. It preserves the source coding for those rounds. The JSON report contains machine-readable totals and evidence. [Audit data](data/wto_party_audit.json)

## Source exceptions

- DS454 is the seven-third-party regression case. Japan is the complainant and China is the respondent. Saudi Arabia, Kingdom of appears only among original third parties in this case. The European Union also requested to join consultations. [DS454](https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds454_e.htm)
- The English shared data mislabeled DS455 with the same substantive record as DS645. The data uses the French WTO Key facts record for DS455, corroborated by the English case page's explicit consultations and panel sections. [English DS455](https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds455_e.htm) · [French DS455](https://www.wto.org/french/tratop_f/dispu_f/cases_f/ds455_f.htm) · [DS645](https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds645_e.htm)
- DS95 lists Japan in the shared original-third-party field despite identifying Japan as the DS95 complainant. The linked DS88 summary places Japan's third-party reservation in DS88. The verified DS95 complainant and respondent are retained. The DS95 original-third-party field is `null` pending an authoritative DS95-specific list. [DS95](https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds95_e.htm) · [DS88](https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds88_e.htm)
- Case-specific evidence for corrections such as those in DS27, DS430, DS490 and DS547 is stored under `party_verification.source_notes`. Compliance lists combine the documented rounds by member, with the original round encoding retained separately. The WTO does not provide a uniform field for other procedural participants. This audit records explicitly named, case-scoped consultation-join requests and available named acceptance evidence. A missing field is `null`; an explicitly empty indexed third-party field is `[]`.

## Advanced search

- Complainant, respondent, third party and any participant filters match exact member IDs. Recognized names, historical labels and Arabic aliases resolve to IDs. Third party includes original and compliance proceedings. Any participant also includes documented procedural participants.
- Within a role, selecting multiple members matches any selected member. AND/OR combines the active role and other search filters. EU and EC have separate identities and a combined search option.
- Flask tests cover all records and source links, DS454's seven original third parties, role isolation, Saudi aliases, exact matching, multiple respondents, compliance parties, AND/OR, country profiles, Saudi Watch, exports and failure safety. Static Pages tests exercise the same role/alias behavior and profiles against the generated site.

## Synchronization

The weekly and manual GitHub Actions workflow fetches the full index and every case page. Unexpected gaps or malformed records stop the update before replacing the last verified dataset. The workflow runs the Flask tests, rebuilds `docs/`, and runs the static search tests before opening a review PR. GitHub Actions must be allowed to create pull requests in repository settings. The live GitHub Pages site updates from `main:/docs` when a verified PR is merged.

## Modified files

- Source extraction and loading — `wto_party_audit.py`, `wto_official_importer.py`, `official_data_layer.py`
- Registry, data and audit totals — `wto_members.py`, `data/wto_members.json`, `data/wto_disputes_official.json`, `data/wto_party_audit.json`
- Flask and Pages — `app.py`, `pages/build.py`, `pages/pages.js`
- Generated Pages output — `docs/index.html`, `docs/pages.js`, `docs/disputes.json`, `docs/countries.json`, `docs/routes.json`, `docs/csv.json`, `docs/similar.json`
- Tests and automation — `tests/test_wto_parties.py`, `tests/pages-party-search.cjs`, `.github/workflows/check-pages.yml`, `.github/workflows/sync-wto-parties.yml`
- Audit report — `WTO-PARTY-AUDIT.md`
