# International Trade Agreements & Disputes Platform

## 1. Architecture and baseline

The inspected production baseline was `6f79187efbbbe4015319baa1b875a5cc88a0675f`. Flask renders the shared Arabic-first interface, the verified dispute database is checked-in JSON, Saudi Watch is a separate analytical overlay, and GitHub Pages publishes the generated `docs/` folder. The existing server-side Anthropic integration has an optional HTTPS backend, request-size and quota limits. All 17 baseline Python tests passed before changes.

ITAD adds a public, read-only SQLite repository under `data/itad-agreements.sqlite3`, plus a Flask representation and a versioned static export. It uses the existing WTO member registry. The WTO dispute data and member registry, Saudi Watch methodology, existing routes, repository name, GitHub Pages URL and hosting remain in place. The brand is updated in the application header, title, metadata, footer, navigation, dashboard and new exports. The agreements workspace supports Arabic RTL and English LTR. Arabic titles are editorial labels, and the English source clauses are original-text excerpts.

The non-destructive SQLite schema defines typed records, exact parties, imported documents, legal provisions, agreement versions, field provenance, agreement/dispute index links and synchronization reports. SQLite is a portable, persistent snapshot used by Flask. GitHub Pages receives the public JSON representation. There is no PostgreSQL migration.

## 2. Official source coverage

| Source | Available inventory verified | Imported | Scope |
| --- | ---: | ---: | --- |
| WTO Legal Texts | Total source inventory not established | 23 | Chosen WTO instruments and protocols discovered in the official legal-text index. |
| WTO Saudi accession package | 1 package | 1 | Accession record and references to the protocol, working party report, goods and services schedules. |
| WTO RTA Database | Unknown | 0 | Direct access attempted. The cloud egress proxy denied the connection. No inventory method or API was assumed. |
| UNCTAD IIA Navigator | Unknown | 0 | Direct access attempted. The cloud egress proxy denied the connection. No IIA or BIT metadata was inferred. |
| Other requested source organizations | Unknown | 0 | Official URLs probed. WTO Data, WTO Documents Online, ICSID, WIPO Lex, OECD, EUR-Lex, GCC, BOE, Umm Al-Qura and GAFT were inaccessible from this environment. |

- **24** records with verified source identity, recognizable official titles or package identifiers, and agreement-specific official links. All **24** are classified as **partially verified** as records. **0** are fully verified across all requested fields. Three have explicit entry-into-force evidence in the checked public sources. The other 21 legal statuses remain unverified.
- **28** official document pages or indexes, hashed from the retrieved bytes. **27** records in the document table are legal text pages and **1** is the official accession index. **436** indexed articles or excerpts, including incorporated GATT text and amended TRIPS text. Full/consolidated legal-text completeness was verified for **0** agreements.
- **1,734** discoverability links derived from existing dispute agreement tags and **12** case-specific, sourced references differentiated as provisions invoked or examined. The first group is not an adjudicator finding. The references include scope and report-authority caveats where available.
- **1** directly verified Saudi instrument and **0** confirmed domestic legal mappings. The Saudi and GCC view uses recorded party identities, not membership assumptions. Party-specific WTO schedules and current treaty application by member remain open.
- **0** failed loads of the selected instruments during the successful snapshot run. Twelve other connector probes were unavailable and have an unknown inventory. The snapshot does not claim full WTO, RTA or investment-treaty coverage.
- Indexing preserves available numbered text and official anchors. Full legal hierarchies, tables, footnote associations, translations, appendix and reservation indexing remain incomplete. Users are directed to the actual source documents for legal reliance.

Sources: [WTO Legal Texts](https://www.wto.org/english/docs_e/legal_e/legal_e.htm) · [Saudi accession package](https://www.wto.org/english/thewto_e/acc_e/a1_arabie_saoudite_e.htm) · [WTO RTA](https://rtais.wto.org/) · [UNCTAD IIA](https://investmentpolicy.unctad.org/international-investment-agreements)

## 3. Implemented workflows

- Agreement exploration with Arabic and English terms, exact party IDs, multiple selections, quoted phrases, exclusion with a leading minus, article/topic filters, legal status, scope, source, verification, sorting and pagination. A party filter shows summaries generated from exact documented relationships.
- Agreement details with documents and extracted text, separate links to tagged WTO disputes and reviewed citations, and a side-by-side comparison of two instruments by exact article or phrase. Links open official documents. CSV and JSON exports are available. Excel, Word and dedicated PDF report production remain pending.
- Existing dashboard indicators include the new agreements inventory. Saudi Watch links to the Saudi and GCC view. Independent Saudi agreement relevance scoring, monitoring by Saudi trade flows, and domestic legal matching remain pending.
- Seven server-side research modes use one existing AI provider integration. Retrieval is lexical with topic synonyms; the server refuses to call the model when selected instruments are missing from the retrieved evidence, and validates model-returned citation IDs against the provided excerpts. Structured citations carry the source, article, original text, version hash, verification date and legal status. The architecture does not independently validate a generated legal conclusion. Live provider output was not tested because GitHub Pages has no configured AI runtime. Embeddings, hybrid semantic ranking and full specialist review workflows are pending.
- Local optional private intake accepts PDF, DOCX, XLSX, TXT, CSV, JSON and HTML, hashes and detects duplicates, reports extracted headings, supports human correction, and stages files in a separate SQLite database outside the repository. PDF uses the system Poppler executable, checks the PDF signature and bounds the input, pages and processing time. It is a local operator tool. Office extraction reads only bounded XML members and ignores external relationships. A downloadable Excel intake template is available in the Sources view. Optional OCR of the first ten PDF pages uses Poppler and Tesseract when an operator supplies installed language codes. Browser upload, server-side access control, malware scanning, full review roles and private storage activation are pending. There is no public upload endpoint.
- A daily/manual GitHub Actions workflow stages an agreement snapshot independently of the WTO dispute update. It refuses a smaller known inventory, invalid IDs, duplicate records and SQLite integrity issues. On failure the prior snapshot is preserved and the run can upload an error report. A successful refresh runs tests and prepares a separate draft update PR. Source expansion, cross-provider conflict reconciliation, and activation of GitHub Actions bot PR permissions still require review.

## 4. Validation and preview

- Baseline: 17 existing tests passed.
- Branch: 24 Python tests passed, including SQLite referential integrity, official document metadata, legal anchors, source-replacement failure, HTTP input validation, mock AI citation acceptance and rejection, private PDF and Office extraction, entity rejection and duplicate prevention. The PDF test requires Poppler. A scanned English PDF was also processed successfully in the local OCR smoke check.
- All three Node artifact tests passed for the existing WTO search, Saudi Watch and the new agreements workspace.
- Chromium checks cover the exact Saudi filter, official details, CSV, article comparison, English LTR, Saudi Watch integration, existing dispute count and a mobile viewport.
- Source sync verified affirmative WTO source content and reported retrieval denials for other connectors. GitHub's scheduled publishing path is review-only and is not enabled on the feature branch.
- The generated site was rebuilt into a clean directory and compared for determinism. The production dispute JSON, member registry and Saudi Watch source directory were checked against the baseline.

To run locally from the feature branch:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python pages/build.py docs
node tests/itad-pages.cjs docs
python -m http.server 3000 --directory docs
```

Open the local site and select **الاتفاقيات الدولية**. Filter by Saudi Arabia to see the verified accession package, or compare GATT and GATS Article II. To test Flask instead, run `gunicorn --bind 127.0.0.1:3000 app:app`. For local PDF intake install Poppler separately and use:

```sh
python -m itad.drafts --db /path/outside/repo/private-drafts.sqlite3 stage agreement.pdf
python -m itad.drafts --db /path/outside/repo/private-drafts.sqlite3 review SHA256
python -m itad.drafts --db /path/outside/repo/private-drafts.sqlite3 review SHA256 --corrections corrected.json
```

For an image-only PDF, pass `--ocr-language eng` to `stage`; install Tesseract and the required language packs first. Allowed review fields are `reviewed_title`, `reviewed_parties`, `reviewed_text` and `notes`. No reviewed draft automatically becomes a public instrument. Keep the local database path outside any served location.

## 5. Files, rollback and approval

- New database and module — `data/itad-agreements.sqlite3`, `itad/{__init__.py,catalog.json,schema.sql,sync.py,research.py,explorer.js,drafts.py,template.py}`.
- Integration and generated static files — `app.py`, `pages/{build.py,pages.js}`, `docs/{index.html,pages.js,itad.js,itad.json,itad-intake.xlsx}`. The existing Saudi Watch JavaScript remains unchanged; its versioned script reference in generated HTML changes with the page build.
- Tests/workflows — `tests/{test_itad.py,itad-pages.cjs}`, `.github/workflows/{check-pages.yml,sync-itad.yml,sync-wto-parties.yml}`.
- Before a production merge, the existing Pages build stays at `main`. If the approved production merge has to be rolled back, revert the merge on `main` through a reviewed PR. The current deploy workflow then republishes the prior generated site without converting or deleting the WTO database.
- This is a tested **partial implementation** on `feature/international-agreements-integration`. A private hosting environment, authenticated uploads, a configured AI backend and source access for RTA/IIA each require separate approval or provisioning. The branch is suitable for testing and review, and does not satisfy all production acceptance criteria.

## 6. WTO RTA export follow-up

The supplied `AgreementsList (2).xls` is a WTO RTA HTML table exported for Excel. Its 391 distinct rows were parsed as inert text and loaded alongside the 24 WTO instruments for a total of 415 records. All 391 have source-file and row provenance. The file did not provide direct record URLs, official agreement IDs, treaty texts, or separate evidence of ratification. The interface links to the catalogue as a general reference and labels the records as partially verified. WTO source status is preserved, including 384 rows marked “In Force” and 7 marked “In force for at least one Party.” Goods and services dates appear as supplied, even when their dates differ. No dates or active status were inferred from notification.

The source explicitly lists Saudi Arabia among the signatories of EFTA–GCC, GCC–Singapore, PAFTA and the GCC agreement. They are returned by the Saudi exact-member filter alongside the previous accession record. “Listed signatory” is maintained separately from “verified party.” Source-only names are given neutral record-local identifiers for filtering, without assigning a sovereign status or ISO code. The raw spreadsheet was not added to the public site. The database retains normalized text, a file SHA-256 and source row numbers. The official RTA website remains unverified from this environment, and the attachment contains no UNCTAD IIA records.

`itad/rta_export.py` and `itad/rta-export.json` provide the replayable ingestion path. Imports are retained when scheduled WTO text refreshes run. For a later export, regenerate the normalized file and run the existing staged synchronization with a report. Any disappearance of existing instrument IDs is blocked for review.

## Supplied UNCTAD IIA results

The locally parsed saved UNCTAD Advanced Search HTML includes 3,998 treaty IDs (3,455 BITs and 543 TIPs). Each entry retains the UNCTAD record URL, parties, reported status, dates as displayed and the hash of the attached page. The 3,741 records with document links retain those links separately from verified text. No document body or live status was verified. This source adds 31 entries with Saudi Arabia as a listed party. The combined catalogue has 4,413 source records. The total can include the same treaty listed by different publishers because cross-source identity has not been independently reconciled.

The raw browser page was kept out of the repository. To reproduce the normalized import locally, run `python -m itad.unctad_export SAVED_PAGE.html itad/unctad-export.json`. The staged SQLite build retains this normalized snapshot. No GitHub Actions job was used to fetch it.

## Saved WTO RTA pages with accessions

The three saved WTO list pages contain 160, 160 and 97 unique records, covering the 417 entries declared by the supplied list. The 391 previously published records matched by name and signature date. The overlapping dates, coverage, type, notification basis and status agreed with the earlier export. Its listed signatories and remarks were retained. The 26 added accessions or enlargements have no structured signatory data in the supplied pages. The combined catalogue contains 4,439 source records.

The interactive row links in the attachments are session-dependent. The supplementary WTO participation map provided 96 card URLs that uniquely matched a row using its name and at least one entry-into-force date. The other 321 rows link to the official list. Card pages and treaty texts could not be opened from the workspace. The browser copies contain no treaty text links.

To reproduce the import locally, download the [WTO participation map data](https://www.wto.org/library/rta/participation_data.js), then run:

```sh
python -m itad.rta_export ORIGINAL.xls itad/rta-export.json --pages PAGE1.html PAGE2.html PAGE3.html --map participation_data.js --checked YYYY-MM-DD
```

The importer rejects incomplete page sets, duplicates and snapshots missing previously imported agreements. File names, hashes and row positions are retained without publishing the saved pages. [WTO list including accessions](https://rtais.wto.org/UI/PublicAllRTAListAccession.aspx)

### Follow-up on WTO record and text links

The matching entries from the legacy WTO map are retained as research evidence. The subsequent attachment set is byte-identical to the three earlier list pages, with row actions implemented as session-dependent ASP.NET postbacks. None contains a card response or a legal text. The public table links to the [official WTO regional agreements overview](https://www.wto.org/english/tratop_e/region_e/region_e.htm) and identifies unverified text links explicitly. The WTO RTA source filter uses the RTA record family, so changing the public reference URL preserves the same 417 search results.
