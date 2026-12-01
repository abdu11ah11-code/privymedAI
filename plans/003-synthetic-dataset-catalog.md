# 003 — Synthetic dataset catalog and workspace redesign

- Status: IN PROGRESS. Approved 2026-12-01 with the recommended options:
  - train and dev downloads;
  - navy/blue colours;
  - Part A first.

  Part A (workspace redesign) DONE 2026-12-01, after a critique-and-refine pass the owner requested: [`docs/DESIGN.md`](../docs/DESIGN.md), CHANGELOG. Part B (catalog) DONE 2026-12-01: `privymed-catalog build`, `#/datasets`, downloads for train/dev. Static Space: no download, regeneration command instead.
- Idea from: owner, 2026-12-01 (O2 in `IDEAS.md`). The source brief is [`003-dataset-catalog-brief.md`](003-dataset-catalog-brief.md), with the board [`003-design-reference.png`](003-design-reference.png).
- This plan is a reshaped version of the brief. The brief describes a platform where institutes upload real data and researchers download it. That conflicts with `CLAUDE.md` and the O1 assessment (see "What we keep from the brief and what we drop" below). This plan keeps the brief's design direction and its catalog experience. It uses only data that the project generates itself.

## What

There are two parts, and each can be shipped on its own.

**Part A: workspace redesign (no new features).** Apply the brief's visual direction to the screens we already have:

- a navy sidebar with a clear active state, on white surfaces and a soft blue-grey background;
- tables first for the Activity, Audit and Users pages;
- one status-badge set used everywhere;
- an Overview page that leads with actions and differs by role.

Before any code, we write a short design-system note: layout, type scale, spacing, colour tokens, components, and how each role's landing page differs. That note is the brief's own "propose the design system first" step.

**Part B: synthetic dataset catalog.** This adds a "Datasets" section that people can browse, search and filter. It covers only the corpora PrivyMed generates itself. There are two levels:

1. **Datasets.** Each split is one entry: v1 train, v1 dev, v1 test-ID and test-OOD.
2. **Document families.** These are the 29 template families inside v1, such as discharge summaries, lab reports and referral letters. They give real records to search and filter on:
   - document type;
   - which entity types occur;
   - split;
   - locale;
   - whether the family has any PII at all.

Each dataset detail page has four tabs:

- **Overview**
- **Characteristics:** document and span counts, entity-type counts, the span schema, and a link to the annotation guide
- **Files:** what can be downloaded
- **Provenance:** the generator commit, the config, the manifest SHA-256 and the regeneration command

**Every number comes from a script.** A new command, `privymed-catalog build`, reads `data/manifests/*.json` and the generated splits and writes `catalog.json`. The UI only displays that file and contains no hard-coded numbers.

**Test splits are sealed.** Test-ID and test-OOD appear with their counts and hashes. They have no download, no example documents and no family examples, and they are marked "Sealed until Milestone 8".

**Downloads.** Only train and dev can be downloaded, and only as the exact files that the manifest hashes cover. Example documents are shown only for train and dev families.

The catalog has no uploads, no access requests and no accounts. It works in both the static Space and the server app.

## Why

- **The owner wants the product to feel like a real research data product.** The brief's design direction is good and fits the project.
- **A dataset catalog is genuinely useful for PrivyMed.** The synthetic corpus is one of the project's main outputs, and today it can only be found through the README and `PROJECT_STATUS.md`. A catalog with provenance and hashes makes the benchmark reproducible and easy to understand.
- **It shows portfolio-relevant skills:**
  - search and filter UX;
  - data-dense tables;
  - a design system;
  - a reproducible data catalog generated from manifests.

  It does this without the legal and safety problems of hosting health data.

## What we keep from the brief and what we drop

| From the brief | Decision | Why |
|---|---|---|
| Visual direction (navy, tables first, few metrics, honest states, a design system first) | **Keep** (Part A) | It fits the project, and the brief's anti-template rules match how we already work |
| Search, filters, active-filter chips, sort, result count, URL state, empty, loading and error states | **Keep** (Part B) | We apply them to real synthetic metadata |
| Dataset detail with tabs | **Keep** (Part B) | Overview, Characteristics, Files and Provenance |
| "Never fabricate metrics"; "mark unimplemented features as unavailable" | **Keep** | This is rule 1 of `CLAUDE.md` |
| Screenshots at desktop and mobile size before calling the UI done | **Keep** | It also closes the current NOT VERIFIED note on the plan 002 screens |
| Institutes upload real datasets; researchers discover and download them | **Drop** | It breaks rule 2 (synthetic only) and the O1 assessment. See "Conflicts" below |
| Bulk upload center, ZIP handling, file library, processing pipeline, previews | **Drop** | Uploads can always contain real patient data, and storing files breaks plan 001's "documents are never stored" guarantee |
| Access requests, grants and revocation | **LATER** | Putting a gate in front of synthetic data that anyone can regenerate would be theatre. It could come back with D1 below |
| Data manager role, invitations, notifications, analytics charts | **LATER / drop** | We already have five roles. Invitations and notifications need email, which is not implemented. Charts would have only four datasets to plot |
| "Do not stop at a plan; begin implementing" | **Overridden** | The owner asked for approval before implementation |

## How we'll know it worked

1. **Numbers are traceable.**
   - A test rebuilds `catalog.json` from the manifests and checks every count and hash.
   - A frontend test fails if a catalog page renders a number that is not in `catalog.json`.
2. **Test splits stay sealed.**
   - A test asserts that test-ID and test-OOD entries have no download URL and no example documents.
   - The build script refuses to read test split files except for their manifest hashes.
3. **Downloads are what they claim to be.** The SHA-256 of each downloadable file matches the manifest.
4. **Search and filters work** (vitest):
   - text search;
   - each filter on its own and combined with others;
   - clearing filters;
   - the "no results" state;
   - filters stored in the URL survive a reload.
5. **No real institutions.**
   - The UI, seed data and screenshots use only fictional names. The catalog's publisher is "PrivyMed (synthetic)".
   - No real hospital names appear (the reference board shows real ones).
   - Nothing claims endorsement or compliance.
6. **The redesign changes no behaviour.**
   - All current Python and vitest tests pass.
   - The anonymous demo and every role behave exactly as before.
7. **The UI is checked in a real browser.**
   - Playwright screenshots at 1280 px and 390 px of every new and restyled page, checked against the brief.
   - An axe accessibility scan with no serious violations (this covers part of R10).
8. **Independent review** by the ECC `react-reviewer`, plus `python-reviewer` for the build script, with no open critical or important findings.

## Approach (steps)

1. **Design-system note** (`docs/DESIGN.md`, short): tokens, type and spacing scales, the table, badge and filter patterns, and the role landing pages. The owner approves it before styling starts.
2. **Part A:**
   - restyle the tokens in `web/src/styles.css` (teal → navy/blue);
   - add the sidebar navigation;
   - add a shared `DataTable` with sorting and pagination, and a shared `StatusBadge`;
   - convert Activity, Audit and Users to that table;
   - give each role its own action-first Overview, using only data the API already returns;
   - take screenshots and iterate.
3. **The catalog build script** (`privymed-catalog build`) creates `catalog.json` from the manifests, with tests, following test-first development. It never opens test split files.
4. **Part B UI:**
   - `#/datasets` (search toolbar, filters, results table);
   - `#/datasets/:id` (tabs);
   - `#/datasets/:id/families/:family`.

   Both the public layout and the workspace link to these pages.
5. **Downloads:**
   - Static Space: we ship dev (and train, if the size is acceptable) as static files.
   - Server: the files are served read-only from `data/synthetic/v1`.
   - Either way, the hash is shown next to the link.
6. **Verify:** Playwright screenshots, the axe scan, and the full test suite.
7. **Review:** independent reviewer agents, then fixes.
8. **Document:** `docs/WEB.md`, `PROJECT_STATUS.md`, `CHANGELOG.md`, `ROADMAP.md`, `IDEAS.md`. Then commit and push.

## Risks and what could go wrong

- **Test-set leakage through the UI.** Showing test examples or family templates in the catalog would put test wording in front of the person who writes the rules and prompts. This is the M3 leak again. Mitigation: test splits are metadata only, enforced by the build script and by a test.
- **Hard-coded numbers that drift.** A number typed into the UI would break rule 1 as soon as the data changes. Mitigation: everything comes from `catalog.json`, which a test checks.
- **Search over a tiny catalog looks silly.** With only 4 datasets, a big filter bar would be decorative, which the brief itself forbids. Mitigation: the filters act on the 29 families, where they are useful, while the dataset list stays a simple table.
- **The redesign breaks working screens.** Mitigation: Part A changes no behaviour, all existing tests stay green, and screenshots are compared before and after.
- **Static Space size limits.** Train is 4,000 documents. If shipping it is too large, the train download points to the regeneration command instead (owner decision 2).
- **Copying the board too closely.** The board has gibberish labels ("Dataseher Detalls"), invented statistics ("248 datasets", "2.5 GB"), real hospital names and stock medical images. We use it for layout only.

## Effort and what it needs from the owner

- **About 4 sessions:**
  - design note and Part A: 1.5;
  - catalog script and Part B: 1.5;
  - review, fixes and docs: 1.
- **Decisions from the owner:**
  1. Approve the reshape: catalog of synthetic data only, no uploads and no access requests.
  2. Downloads: train and dev (recommended), dev only, or metadata only.
  3. Colours: move from the current teal to the brief's navy/blue (recommended), or keep teal and adopt only the layout ideas.
  4. Order: Part A first (recommended, since it is lower risk and improves existing screens), or Part B first.
  5. Review the design-system note before styling starts.

## Later ideas (not in this plan)

- **D1: institute-generated synthetic datasets.** An institute admin picks generator settings (families, size, seed), the server generates a synthetic corpus, and the institute publishes it to the catalog. Nothing is uploaded, so everything is synthetic by construction. This is where access requests and "saved datasets" could make sense.
- **D2: saved datasets and saved searches for signed-in users.**
