# Saudi Watch implementation report

**Status:** Tested review build. Approval and additional evidence review are required before a production merge.

## Scope and results

The previous Saudi Watch tab showed Saudi participation cards and text-based topic filters. The enhanced tab uses the same navigation, design components, dispute details modal, Flask app and GitHub Pages build. The verified WTO dispute dataset and member registry are byte-for-byte identical to `main`.

| Measure | Result |
| --- | ---: |
| Disputes screened by the overlay | 646 |
| Disputes with at least one Saudi relevance signal | 434 |
| Disputes with recorded Saudi participation | 62 |
| Disputes with evidence of a direct Saudi connection | 3 |
| Disputes with individually reviewed analytical notes | 8 |
| Disputes with verified Saudi domestic legal mappings | 0 |
| Disputes with partial impact assessments | 3 |
| Disputes with completed multidimensional impact assessments | 0 |
| Disputes with completed SARI scores | 0 |
| Disputes with provisional or pending SARI assessments | 646 |
| Supplemental official evidence links verified for this review | 20 |
| Previously unresolved WTO party records carried forward | 1 (DS95) |

The 434 relevance signals include GCC membership, recorded participation, historical trading-partner associations and reviewed subject-matter connections. The 416 trading-partner associations use principal parties and the WTO profile's 2021 merchandise origin and destination breakdown. They do not establish exposure. DS606 verifies the measure's scope and Saudi origin. Its trade value, present duty status and quantified impact remain open. [WTO dispute index](https://www.wto.org/english/tratop_e/dispu_e/find_dispu_cases_e.htm) · [Saudi WTO Trade Profile](https://www.wto.org/english/res_e/statis_e/daily_update_e/trade_profiles/SA_e.pdf)

## Functionality and data

- The ten Saudi Watch sections contain calculated, clickable indicators, nine charts, multiple-selection search with AND/OR logic, date and score ranges, priority and date sorting, an early-warning queue and case-linked details. The advanced filters operate on the Saudi Watch overlay alone.
- Formal complainant and respondent roles trigger mandatory monitoring independent of SARI. Original third-party, compliance third-party and procedural roles remain distinct.
- The overlay is keyed by DS number and combines the audited WTO fields, structured milestone observations, curated evidence and transparent analytical classifications. It separates invoked legal provisions from examined issues and distinguishes adopted reports, unadopted reports, unresolved appeals, Article 25 awards and compliance reports wherever evidence supports those types. Full report symbols and paragraphs are given only where identified. No AI output is needed to use the module. [DS567 panel report](https://www.wto.org/english/tratop_e/dispu_e/567r_e.pdf) · [DS591 arbitration award](https://www.wto.org/english/tratop_e/dispu_e/591arb25_e.pdf) · [DS600 panel report](https://www.wto.org/english/tratop_e/dispu_e/600r_e.pdf)
- SARI v0.1 uses the seven requested weights. A missing criterion remains unscored, excludes the record from final-score ranking, and widens its displayed range. Completeness is the percentage of criterion weights supported by evidence, and confidence is displayed independently. Weights are configurable in code. Administrator editing would require authorization support, which the public static site does not provide.
- Representative checks include a lead party (DS606), a respondent with an unadopted report (DS567), a third party (DS454), a non-participant with a legal reference (DS591), and a missing official role field (DS95). Arithmetic tests include 25 weighted points from participation alone and 60 points when all seven criteria score 3/5. These checks support review of the proposed methodology. They do not calibrate policy thresholds or validate economic effects.
- The existing scheduled workflow verifies the dispute data before refreshing Saudi Watch milestone evidence, calculating the overlay, running both suites and building the deterministic Pages artifacts. Missing pages, mismatched inventories and failed tests block the update PR. The last deployed dataset remains available. Material date and case changes enter a deduplicated audit log with event date and observation date kept distinct.
- The alert queue contains historical and recent monitoring leads. It distinguishes consultation initiation from later developments. Keyword and partner signals are candidate flags, and their date is the official procedural date where available. They do not prove a current restriction or measured Saudi exposure.

## Evidence limits and follow-up

Saudi legal instruments are listed as research candidates. The Bureau of Experts, Umm Al-Qura, GAFT, GASTAT, GCC Secretariat and ZATCA endpoints were inaccessible from this environment. No current domestic text, version, article, legal equivalence or binding statutory assignment was inferred. The five entity referrals use the WTO Secretariat's 2021 review, with historical remit identified as such. The WTO accession index verifies the protocol, Working Party report and goods and services schedule references. The applicability of individual commitments, MFN exemptions and amendments still needs legal review. [WTO accession package](https://www.wto.org/english/thewto_e/acc_e/a1_arabie_saoudite_e.htm) · [Saudi Arabia trade policy review](https://www.wto.org/english/tratop_e/tpr_e/s407_e.pdf)

Only plain, dated milestones in the official structured fields and checked case-specific milestones are shown. Compound or undated markers are not converted into guessed dates. The WTO article-level field is unpopulated in the baseline snapshot; the overlay uses the existing agreement-level tags and the reviewed case-specific provisions. Most disputes have screened rather than individually researched assessments. Legal mappings, verified Saudi trade series at product and market level, precise HS/CPC matching, current entity remits and calibrated SARI thresholds remain evidence work. [DS95](https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds95_e.htm)

## Testing and preview

- Python unit suite covers the existing WTO regression checks plus Saudi role boundaries, evidence separation, structured source issues, numerical scoring, source references, and synchronization deduplication.
- Node suites check both the existing site and Saudi Watch static APIs, every populated facet, combinations, role isolation, date filtering, score exclusion, KPI counts and subdirectory URL resolution.
- Chromium smoke checks covered the ten tabs, five kinds of interactions (KPI, facet, role filter, date-based alerts, case details), the existing search and a 390px viewport.
- Rebuilding Pages into a clean directory produces identical output. The verified baseline files are unchanged. All tests use the existing Flask/static modes and need no AI credentials.

To view the branch locally:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python pages/build.py docs
node tests/pages-party-search.cjs docs
node tests/saudi-watch-pages.cjs docs
python -m http.server 3000 --directory docs
```

Open the local site, then select **متابعة السعودية**. Select the Saudi complainant indicator and open DS606. In the relevant cases tab, filter by original third party and search DS454. Its record should show third-party participation, a separately labeled legal authority, and a pending SARI assessment.

## Modified files

- Saudi Watch analysis and synchronization — `saudi_watch/__init__.py`, `saudi_watch/evidence.json`, `saudi_watch/milestones.json`, `saudi_watch/updates.json`, `saudi_watch/sync.py`.
- Saudi Watch UI and existing integration points — `saudi_watch/watch.js`, `app.py`, `pages/build.py`, `pages/pages.js`.
- Generated GitHub Pages files — `docs/index.html`, `docs/pages.js`, `docs/saudi-watch.js`, `docs/saudi-intelligence.json`.
- Testing and actions — `tests/test_saudi_watch.py`, `tests/saudi-watch-pages.cjs`, `.github/workflows/check-pages.yml`, `.github/workflows/sync-wto-parties.yml`.
- This report — `SAUDI-WATCH-REPORT.md`.
