# Design system (plan 003, Part A)

- Status: **IMPLEMENTED** (Part A, 2026-12-01). The owner asked for a critique and refinement pass after seeing the proposal, and the system was refined in three screenshot-review passes (see CHANGELOG). Differences from the proposal are listed below.
- Scope: the look of the screens that already exist, plus the patterns that the dataset catalog (Part B) will reuse. Part A changes no behaviour.
- Source: the brief [`plans/003-dataset-catalog-brief.md`](../plans/003-dataset-catalog-brief.md). The board [`plans/003-design-reference.png`](../plans/003-design-reference.png) is used for layout direction only. We take nothing from it that is text, a number, an image or a real institution name.

## Principles

1. **Data first.** Tables and lists carry the page. Summary numbers are few and compact, and each one answers a question the role actually has.
2. **Colour means something.** Navy marks where you are and what the main action is. Green, amber, red and blue mean status. Nothing is coloured for decoration: no gradients, glass effects or stock imagery.
3. **Honest states.** Every list has a loading, an empty and an error state. Anything that is not built says so with a "Planned" badge, as the site does today.
4. **Each role gets its own landing page.** Each Overview leads with what that role has to do next (see "Role landing pages" below).
5. **Accessible by default.**
   - Every text colour pair reaches at least 4.5:1 contrast. The check is `uv run python scripts/contrast.py`, which fails below 4.5.
   - Focus is always visible.
   - Touch targets are at least 36 px (44 px in the mobile drawer).
   - Every interactive pattern works with the keyboard.

## Layout

- **Workspace:**
  - a fixed **navy sidebar**, 240 px wide;
  - a white top bar, 56 px high, with the institute name, the user and their role badge, and Sign out;
  - content on a soft blue-grey background, at most 1280 px wide, with 24 px padding.
  - Below 900 px the sidebar becomes a drawer, as it does now.
- **Public site:** it keeps its horizontal header, because it is a marketing and docs site rather than an app. Only the tokens change, so it matches.
- **Page structure:**
  - a page head: title, one-line description, and the primary action on the right;
  - then the main table or form;
  - then any secondary information.

## Colour tokens (light)

| Token | Value | Use |
|---|---|---|
| `--bg` | `#f4f6fa` | Page background (soft blue-grey) |
| `--surface` / `--surface-2` | `#ffffff` / `#eef2f7` | Cards and tables / table headers and hover |
| `--border` / `--border-strong` | `#e1e6ee` / `#c9d1dd` | Hairlines / inputs |
| `--text` / `--text-2` / `--text-3` | `#101828` / `#44516a` / `#5d6b82` | Ink / secondary / muted |
| `--accent` | `#1d4f91` | Primary buttons, links, focus of the active item |
| `--accent-hover` / `--accent-soft` | `#173f75` / `#e8eef8` | Hover / selected tab and segment |
| `--nav-bg` / `--nav-active` | `#0f2744` / `#1c3d6b` | Sidebar / active sidebar item, which also gets a 3 px left bar in `#8ab4f8` |
| `--nav-text` / `--nav-muted` | `#c7d2e3` / `#8fa3c0` | Sidebar links / group labels |
| Status: success, warning, danger, info | unchanged | The current soft-background badge pairs |

- **Dark mode** stays (`prefers-color-scheme`). It uses accent `#8ab4f8` with ink `#0b1a33` on buttons, and a sidebar `#0b1220` that is slightly darker than the surface.
- **Entity highlight colours** (PATIENT … HOSPITAL) do not change, because users already know them from the demo.

## Type and spacing

- **Font:** Inter / system UI as now. Numbers in tables use `font-variant-numeric: tabular-nums`.
- **Scale in the workspace** (smaller than now, as the brief asks for no giant headings):

  | Element | Size and weight |
  |---|---|
  | Page title | 22 / 650 |
  | Section heading | 16 / 620 |
  | Body and table text | 14 |
  | Table header and caption | 12.5 |
  | Stat value | 22 / 650 |

  The public site keeps its 30 px h1.
- **Spacing:** the existing 4 px scale (`--s1` … `--s16`). Table cells use 10 × 12 px. The gap between sections is 20 px.
- **Radii and shadows:** radii are 6 px for controls and 8 px for surfaces, as now, with one hairline shadow. Cards are not nested inside cards.

## Components

| Component | Behaviour | Used by |
|---|---|---|
| **Sidebar** | Groups (Workspace, Institute, Support, and in Part B Datasets). Hides links the role can't use; the backend still enforces permissions. Active item: `aria-current="page"` plus the left bar | All workspace pages |
| **PageHead** | Title, description, actions (exists) | All pages |
| **DataTable** (new, shared) | Column headers sort with `aria-sort`; client-side pagination at 25 rows with "Showing 1–25 of N"; skeleton rows while loading; built-in empty and error states; on narrow screens the table scrolls inside its own frame, never the page | Activity, Audit, Users; catalog families (Part B) |
| **StatusBadge** (one component) | The tones neutral, info, success, warning and danger, plus fixed labels: Implemented · Planned · Demo data · Active · Awaiting first sign-in · Downloadable · Sealed until M8 · Submitted · Approved · Rejected | Everywhere badges appear today |
| **FilterBar** (Part B) | Search box (debounced 200 ms), filter selects, active filters as removable chips, "Clear all", result count, sort. State lives in the URL | Catalog |
| **Tabs** | The existing tab pattern with arrow-key support | Dataset detail (Part B) |
| **Stat** | A compact label and value. At most 4 per page, always secondary to the main table or actions | Overviews |
| **Empty / Skeleton / Alert** | Empty and Alert exist; Skeleton is new (grey bars, no shimmer animation) | Everywhere |
| **Confirm** | Destructive actions ask for confirmation. Today that is the browser's `confirm()`, kept as is in Part A (no behaviour change) | User delete |

Icons come from the existing `lucide-react` set only, at 16 px in the navigation and 14 px in buttons.

## Role landing pages (Overview)

Each Overview uses only data the API already returns. No endpoints are added in Part A.

| Role | First thing on the page | Then |
|---|---|---|
| Owner / admin | **Needs attention**: accounts awaiting first sign-in (from the users list), with a link to Users | Policy summary with "Edit policy"; compact institute totals; the last 5 audit events |
| Reviewer | **Recent institute activity** (the last 10 audit events) | A "Process a document" action; totals |
| Researcher | **Process a document** (primary action); **Browse datasets** (after Part B) | Their own last 5 activity rows; the policy, read-only |
| Viewer | **Institute totals** and entities by type | — |

An empty state on each page explains what will appear there and why.

## What changed from the proposal

The owner judged the first proposal too template-like and compact. These changes came out of the screenshot reviews:

- **Bigger type and more space.**
  - Body text is 15 px (14 px in tables), and captions are never under 12.5 px.
  - Page titles are 26 px, not 22.
  - Table cells are 12 × 16 px, and surfaces have 10 px radii.
- **No top bar on desktop.** The institute, role, user and Sign out live in the 256 px navy sidebar. On mobile a navy top bar holds the menu.
- **A brand mark that shows the product.** It is a line of text with one word redacted. The first three-bar version read as a menu icon.
- **No stat-card row on the Overview.** The Overview is built from the main action, "Needs attention", recent activity, the policy in effect and totals.
- **Colour carries meaning, not decoration.**
  - The status dot appears only on status badges, not on roles or step labels.
  - Entity colour sits in a small square on a neutral chip.
  - The activity feed carries no chips at all.
- **Policy choices explain their consequences.** Checkbox tiles stay neutral; only the selected radio choice is filled.

## Release 1.2.4 changes

These replace the workspace parts of the sections above (owner request, 2026-12-11). The public site is unchanged.

- **Sidebar:** light and neutral, not navy. It uses its own tokens, `--side-bg` (`--surface`), `--side-active` (`--accent-soft`), `--side-text` (`--text-2`) and `--side-line` (`--border`), so dark mode follows the surface colours. Only the current page is coloured, in `--accent` on `--accent-soft`; the 3 px left bar is gone. The `--nav-*` tokens remain for the public site's brand mark and call-to-action band.
- **Width and density:** the sidebar is 240 px with 6 x 10 px items, so the whole menu, Help and Sign out fit on a 1440 x 900 screen. The mobile top bar is light with a hairline border.
- **Type:** workspace text is 14 px, page titles 24 px.
- **Overview:** "Process a document" is a plain panel with the one primary button, not a dark banner.
- **Tables in panels:** first and last cells use 24 px padding, so columns line up with the panel title. Entity chips in tables are 22 px high.
- **Checked:** headless Edge screenshots at desktop, tablet and phone, light and dark; axe scan 222 views, 0 violations, 0 overflow (`web/scripts/a11y.mjs`).

## Known limits

- **Pagination is client-side.** The audit endpoints already cap results at 50 rows. Server-side pagination would change the API, so it is out of Part A's scope and is listed as LATER.
- **Contrast is checked by formula only.** A real browser screenshot pass (1280 px and 390 px) and an axe scan are part of plan 003's acceptance tests. Until they are done, the UI is NOT VERIFIED in a browser.
