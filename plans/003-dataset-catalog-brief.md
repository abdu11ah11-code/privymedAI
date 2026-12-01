# 003 — Dataset discovery & institute workspace (owner's brief)

- Status: PROPOSED — not approved for implementation yet
- Idea from: owner, 2026-12-01 (Word brief "PrivyMed Human-Designed SaaS Master Prompt", converted verbatim below)
- Design reference board: [`003-design-reference.png`](003-design-reference.png) (layout direction only)

> **Note for Claude:** `CLAUDE.md` and the existing plans (001, 002, `IDEAS.md` O1 assessment) still apply
> and take precedence. This brief asks for institutes to upload datasets that researchers can
> discover and download, which conflicts with the synthetic-only rule and the O1 assessment.
> Before writing any code, reconcile the brief with the current project and propose a scoped plan
> using the template in `plans/README.md`.

---

**PRIVYMED**

**HUMAN-DESIGNED SAAS — MASTER PROMPT**

Visual direction + complete product and engineering requirements  
Give this document to Claude Code in VS Code


*Dashboard board is a concept reference only. Claude must create a real, coherent product UI—not copy mock text or reproduce the image literally.*

# NON-NEGOTIABLE DESIGN DIRECTION — READ BEFORE CODING

**Do not build a “vibe-coded” UI.** No generic AI dashboard template, excessive rounded cards, random gradients, glassmorphism, giant empty hero sections, decorative charts, arbitrary icons, fake metrics, or repeated card grids.

**Design like a real product team.** Treat this as a mature healthcare research SaaS with a specific visual system and deliberate information hierarchy. Build coherent screens and workflows, not disconnected components.

**Use a restrained visual system.** Light neutral canvas, white content surfaces, dark ink typography, quiet navy/blue accents, subtle borders, minimal shadows. Colors should communicate status and actions—not decorate.

**Make data the visual focus.** Research catalog should be table/list-first with strong search and filters. Institute file management should use practical tables, bulk actions, sortable columns, and processing status. Dataset details should use tabs or clear sections and structured metadata. Use charts only for meaningful analytics.

**Avoid dashboard-card overload.** Use only a few summary numbers when they answer a user question. The researcher dashboard should prioritize “find datasets”; the institute dashboard should prioritize “manage datasets and uploads.” Do not force the same layout on both roles.

**Use authentic content and typography.** Use realistic but synthetic example labels, readable text, consistent type scale, carefully chosen iconography, and proper alignment. Do not use generated gibberish, placeholder paragraphs, fake data presented as real, or inconsistent icon sets.

**Micro-interactions should be purposeful.** Design clear hover/focus states, keyboard accessibility, loading skeletons, empty states, error recovery, confirmation for destructive actions, and responsive behavior. Animations should be rare and subtle.

**Do not copy the reference literally.** Use the attached visual board to understand the intended professional direction. Improve it with your own design decisions. The image may contain inaccuracies; never copy erroneous text, labels, or fake statistics.

**Build and inspect actual pages.** After implementation, run the app, inspect screenshots of the real pages at desktop and mobile sizes, compare them with this design brief, and iterate. Do not declare UI finished from code review alone.

**Before coding UI, propose the design system.** Briefly define page layout, navigation, typography scale, spacing scale, color tokens, component patterns, and how researcher and institute workflows differ. Then implement consistently.

## Specific screen design guidance

**Researcher dashboard —** Compact top welcome/search area, quick links or a small number of meaningful counters, recently viewed/saved datasets, and useful discovery categories. Search should dominate the page. No huge decorative banner.

**Dataset discovery —** Use a proper search toolbar, filter controls that can be cleared, visible active filters, result count, sort, and a data-dense but readable result list/table. Dataset rows/cards show institute, disease/specialty, formats, and access state.

**Dataset detail —** Title and institute identity; clear access status and primary action; organized overview, characteristics/schema, files, access, and institute information. Avoid clutter and fake imagery.

**Institute overview —** Organization context and actionable operational information: uploads requiring attention, processing failures, pending requests, and recent activity. Summary metrics are compact and secondary to actions.

**Upload wizard —** A focused step-by-step flow with a real upload queue, file validation, dataset metadata, access settings, review, and truthful progress. The interface must not overwhelm users with a wall of fields.

**File library —** A practical file-management table with search, filters, bulk selection, status, dataset association, dates, and contextual actions. Support large file collections through backend pagination.

# COMPLETE MASTER PROMPT

# PRIVYMED — NEXT-LEVEL HEALTHCARE DATA DISCOVERY & MANAGEMENT SAAS

## ROLE

Act as a Principal SaaS Architect, Senior Full-Stack Engineer, UX/UI Designer, Data Platform Engineer, Security Engineer, and Product Manager working inside my existing codebase using Claude Code in VS Code.

I am a beginner in some areas. Make professional engineering decisions, explain important decisions clearly, and build functionality rather than superficial mockups.

## PRODUCT VISION

PrivyMed is a healthcare data discovery and management platform connecting healthcare institutes and authorized research users through an organized, searchable, permission-controlled dataset catalog.

Two primary experiences:

Researcher/Data User: searches and explores authorized dataset metadata, filters by hospital, disease, specialty, department, format, and other metadata; saves datasets and searches; requests access; tracks request status; downloads only when authorized.

Hospital/Institute: manages its organization workspace, profile, team, datasets, bulk file uploads, metadata, processing, visibility, access requests, and analytics.

## VISUAL REFERENCE — FOLLOW THE ATTACHED DASHBOARD BOARD

Use the dashboard reference image embedded in this document as a visual direction for layout, information hierarchy, and component composition—not as a pixel-perfect copy and not as a substitute for usability.

The board contains six example views:

1\. Researcher dashboard — welcome/search, summary stats, recent datasets, categories.

2\. Dataset search — large search, multi-filter row, result cards, institute/disease filtering.

3\. Dataset details — overview, characteristics, files, access, institute information.

4\. Institute dashboard — organization metrics, activity, processing, recent events.

5\. Upload wizard — guided steps, drag-and-drop, supported formats, review flow.

6\. File library — searchable files table, filters, status, dataset association, actions.

Visual style to target:

Calm, premium healthcare research SaaS.

Navy / deep blue navigation, white surfaces, soft blue-gray backgrounds, restrained blue accents.

Clear typography and compact but readable data density.

Strong alignment, deliberate spacing, consistent cards and tables.

Sidebar navigation with clear active state.

Use charts only where data meaningfully benefits from visualization.

Prefer clean tables for file/catalog management.

Include visible statuses (available, private, processing, failed, pending review, access requested, approved).

Responsive layout for desktop, tablet, and mobile.

Professional and accessible contrast, keyboard focus, and touch targets.

Avoid generic AI-template styling: no excessive gradients, glassmorphism, random colors, decorative charts, giant headings, repeated empty cards, or unnecessary animation. Do not reproduce the image’s inaccurate/gibberish text; all UI text must be real, readable, accurate, and carefully proofread. Use the reference to understand layout only.

## 1. FIRST: AUDIT THE EXISTING PROJECT

Before editing:

1\. Inspect the repository, framework, languages, folders, database, auth, APIs, styling, components, migrations, tests, and deployment.

2\. Identify working, partial, mocked, broken, and missing features.

3\. Review current design and security issues.

4\. Avoid replacing working code unnecessarily.

5\. Report current stack, architecture, key gaps, risks, and a milestone plan.

6\. Then proceed with implementation unless a major choice needs my approval.

## 2. MULTI-TENANT SAAS ARCHITECTURE

Support multiple hospitals, institutes, research organizations, individual researchers, members per institute, platform administrators, organization-specific datasets, and permission-controlled files.

Each institute is a tenant. Enforce tenant isolation server-side and at the data-access layer. Never rely only on frontend hiding/filtering.

Institute A must never access Institute B’s private datasets, files, upload jobs, analytics, members, access requests, or modify/delete their resources—even by changing IDs, URLs, or API requests. Test this explicitly.

## 3. ROLES AND PERMISSIONS

Implement a proper permission system with sensible roles:

Platform Admin: platform-level organization/account operations and permitted support tasks, with audit logging and defined access boundaries.

Institute Owner: organization profile, members, roles, datasets, uploads, requests, and settings.

Institute Data Manager: upload, organize, edit metadata, review processing, publish eligible catalog metadata, and manage permitted requests.

Institute Member: view permitted organization information and perform allowed actions.

Researcher: discover authorized datasets, save, request access, track requests, and download only when granted.

Read-only/Viewer: view permitted information without modification.

Use permission checks, not role-name checks alone. Prevent privilege escalation and users granting permissions beyond their authority.

## 4. RESEARCHER DASHBOARD

Build a polished researcher dashboard with:

Welcome and prominent dataset search.

Real summary metrics based on backend data: discoverable datasets, saved datasets, pending requests, approved access.

Recent/recommended datasets only when grounded in actual catalog data.

Recently viewed datasets, favorites, saved searches.

Quick categories/specialties.

Recent access request activity.

Clear quick actions.

Never fabricate metrics, recommendations, or activity.

## 5. DATASET DISCOVERY / SEARCH

Create a functional catalog search across metadata the user is authorized to discover.

Searchable fields when available:

Dataset title and description.

Institute/hospital name.

Disease/condition.

Specialty and department.

Category and tags/keywords.

File format and available metadata.

Filters:

Institute/hospital.

Disease/condition.

Specialty.

Department.

Category.

Data type and format.

Collection date/year range if available.

Region only when appropriate and available.

Size/record-count range only when verified.

Access type/status.

Recently added/updated.

Implement combined filters, debounced search where appropriate, clear filters, sorting, result count, pagination or efficient infinite scrolling, loading/empty/no-results/error states, and URL state where appropriate. Search must query real backend data; it cannot be a decorative box or only filter a small hardcoded array.

Apply authorization before exposing search results, facets, counts, previews, suggestions, or snippets. Do not leak private dataset metadata through search.

## 6. DATASET CARDS AND DETAILS

Dataset cards should show appropriate metadata:

Title, institute, short description.

Disease/condition, specialty, category.

Available formats and tags.

Updated/added date.

Access status.

Save/favorite and request-access actions.

Dataset detail page sections:

Overview: title, description, institute, specialty, disease, department, category, tags, collection period if available, status, update date.

Data characteristics: file formats, file count, verified record count, size, schema/columns, variables, data dictionary, documentation, collection method and quality notes when supplied.

Files: list only files the current user is authorized to see.

Access: distinguish discoverable metadata from restricted content, show permissions/request state and allowed actions.

Institute profile: show public/intended organization information only.

Do not reveal patient-level data through dataset cards, catalog snippets, previews, or public metadata.

## 7. INSTITUTE WORKSPACE

Build a separate organization-focused dashboard—not a renamed researcher dashboard.

Institute navigation should include:

Overview.

Dataset Management.

File Library.

Upload Center.

Access Requests.

Institute Profile.

Team & Members.

Analytics.

Activity/Audit Logs.

Settings.

Show only features/actions permitted for the current member.

Institute overview should include real metrics: datasets, files, storage usage, processing jobs, failed jobs, drafts, published/discoverable metadata, pending access requests, recent uploads, recent activity, and quick actions. Avoid fake statistics.

## 8. BULK UPLOAD CENTER

This is a core feature. Make uploads convenient for institutes that may have many files.

Allow:

Drag-and-drop and browse.

Multiple files and batch uploads.

ZIP uploads.

Files grouped into a dataset or several datasets.

Create/select dataset during upload.

Upload accompanying documentation/data dictionaries.

Add/edit metadata.

Individual and overall progress.

Validation feedback.

Cancel/remove pending files where supported.

Retry/resume where supported.

Save as draft.

Upload history and errors.

### Supported formats (secure allowlist; only implement formats the project can reliably support)

Documents: PDF, DOCX, TXT, RTF, Markdown.

Spreadsheets: CSV, XLSX, TSV.

Structured: JSON, XML, Parquet if supported by existing stack.

Images: PNG, JPG/JPEG, TIFF if supported.

Archives: ZIP containing supported files.

Do not literally accept every file extension. Validate extension, MIME/content signature where feasible, enforce size/resource limits, reject executable/unsafe files, and handle archives safely. Do not extract archives blindly or permit path traversal, archive bombs, or unsafe nested content.

### Upload wizard

1\. Select files — filename, type, size, validation.

2\. Dataset information — name, description, disease/condition, specialty, department, category, tags, collection dates, data source, research purpose, formats, documentation, verified record count, custom metadata.

3\. Institute information — use authenticated tenant profile; do not repeatedly ask for data already stored. If user belongs to several institutes, allow permitted workspace selection.

4\. Visibility/access — draft/private, institute-only, metadata discoverable with restricted data, request-based access, or other policy-supported states. Backend must enforce it; selecting a visibility option must not automatically expose data.

5\. Review — show all selections and allow corrections.

6\. Upload/processing — report real progress and pipeline states.

## 9. FILE LIBRARY

Show all files belonging to the active institute that the signed-in user is authorized to view.

Features:

Search, filters, sorting, pagination.

Preview when safe and supported.

Authorized download.

Edit display metadata.

Replace/version file where permitted.

Archive/delete where permitted.

File details.

Associated dataset.

Upload and processing history.

Filters include filename, dataset, type, date, processing status, disease, specialty, department, size, and uploader. Make the library usable at thousands of files—avoid loading everything at once.

## 10. FILE PROCESSING PIPELINE

Use explicit states, such as:

Upload initiated / uploading / uploaded.

Validation pending / validating.

Quarantined if required.

Processing.

Extracting metadata/text.

Preview generation (when supported).

Search indexing.

Awaiting metadata review.

Completed.

Failed.

Cancelled.

Store appropriate metadata: file ID, tenant ID, dataset ID, display filename, secure storage key, type, size, checksum, uploader, timestamp, status, processing timestamps, extraction status, error information appropriate to the user, and version.

Use background jobs for expensive work if the stack supports them. Processing must be retryable and avoid unnecessary duplicate work. Never call an upload “processed” when it is only stored.

## 11. METADATA EXTRACTION

Where supported, extract metadata automatically and mark it as machine-generated pending review.

Documents: title, text for search, useful metadata, structure, safe preview.

Spreadsheets: sheets, columns, inferred types, limited safe preview, draft data dictionary, missing-value summaries if appropriate.

Structured data: schema, field names/types, verified record counts.

ZIP: safely inspect contents before extraction; validate files; apply size, nesting, and expansion limits; reject unsafe entries.

Make parsers modular and extensible. Never invent institute names, disease labels, metadata, row counts, or descriptions. Do not expose sensitive content through previews or search snippets.

## 12. INSTITUTE PROFILE

Fields as appropriate:

Institute legal/display name and type.

Hospital/university/research organization name.

Logo, description, website.

Address, country, region, city.

Contact details and contact person.

Departments, specialties, research areas.

Organization identifier if applicable.

Verification status.

Data-sharing policy.

Profile completeness.

Allow authorized edits. Do not expose private contact information unless explicitly designated for public display.

## 13. TEAM MANAGEMENT

Authorized institute owners/admins can:

View members.

Invite members.

Assign/change roles.

Remove members.

See invitation status.

Cancel/resend invitations.

Manage permitted roles/permissions.

Prevent privilege escalation and implement secure invitation flows.

## 14. ACCESS REQUEST WORKFLOW

Researchers can request access with research purpose and intended use, view status, cancel where permitted, and see decisions.

Institute reviewers can filter/view pending requests, review researcher and dataset information, approve, reject, request additional information, add decision notes, and set access duration if supported.

Every decision should be auditable. Submission does not grant access automatically. Implement access grants and revocation where supported.

## 15. ANALYTICS

Institute analytics may include real data:

Dataset/file totals.

Storage usage.

Upload volume over time.

Processing success/failure.

Dataset distribution by specialty, disease, category, and file format.

Pending/approved access requests.

Activity.

Most viewed/requested datasets only if tracking is implemented and appropriate.

Use charts when they help. Date filters, loading, empty, and error states. Never fake metrics.

## 16. NOTIFICATIONS

Implement in-app notifications for relevant events:

Upload/processing completion or failure.

Metadata review.

Access request received/approved/rejected.

Invitations.

Role changes.

Dataset updates.

Provide unread count, mark-read, mark-all-read, and preferences where appropriate. Email may be added if the existing architecture supports it.

## 17. SECURITY AND PRIVACY

Do not claim HIPAA/GDPR or other regulatory compliance merely because security features exist. Use synthetic, de-identified, or explicitly authorized data in development; never use real patient data in test fixtures.

Implement appropriate controls:

Authentication and authorization.

Tenant isolation.

Secure private storage.

Server-side access checks.

File validation and limits.

Safe archive handling.

Rate limits where appropriate.

Authorized downloads and safe expiring URLs if used.

Session security and CSRF protection where applicable.

Input validation/output encoding.

Safe errors.

Audit logs.

Protection against insecure direct object references.

Secure credential handling and secrets management.

Backup, retention, and deletion considerations.

Do not leak sensitive information through logs, notifications, analytics, URLs, filenames, previews, or error messages. Production use with identifiable health information requires proper legal, privacy, security, and organizational review.

## 18. AUDIT LOGS

Track important events: login/logout/failed login, upload, replacement, deletion, dataset creation/edit/publication/archive, access request/approval/rejection/revocation, download, permission change, invitations/removal, and profile changes.

Include actor, tenant, event, target resource, timestamp, outcome, and appropriate metadata. Never log passwords, tokens, or unnecessary file contents. Protect logs from unauthorized modification.

## 19. DESIGN SYSTEM / UX

Create a coherent product design system: colors, typography, spacing, buttons, inputs, tables, cards, navigation, badges/statuses, dialogs, focus states, responsive behavior.

Target a restrained navy/blue/white/soft gray healthcare research aesthetic based on the embedded reference board. Maintain consistent hierarchy, spacing, readability, accessibility, and responsive layout.

Use:

Tables for file/catalog management where appropriate.

Cards for summaries and dataset discovery.

Clear filters and search.

Helpful empty states.

Skeleton/loading states.

Clear errors and success feedback.

Keyboard accessibility and visible focus.

Mobile-friendly navigation and controls.

Avoid excessive gradients, glass effects, random colors, decorative charts, oversized headings, clutter, unnecessary animations, generic template repetition, and placeholder buttons.

## 20. RESPONSIVE

Support desktop, laptop, tablet, and mobile. Sidebar adapts; tables do not overflow; filters become usable mobile controls; forms and upload controls remain readable; touch targets are appropriate.

## 21. DATABASE

Review/implement a maintainable schema as needed:

Users, Organizations, Memberships, Roles/Permissions, Invitations, Datasets, Files, File Versions, Processing Jobs, Metadata, Tags/Categories, Access Requests, Access Grants, Saved Datasets, Saved Searches, Notifications, Audit Events, Storage records.

Use correct relationships, foreign keys, indexes, constraints, tenant scoping, migrations, timestamps, and deletion strategy. Avoid overengineering.

## 22. SEARCH ARCHITECTURE

Use the existing stack’s reliable search capabilities first. Introduce a dedicated search engine only if justified and explain trade-offs.

Search must support metadata terms, filters, sorting, pagination, indexing updates, tenant isolation, permission-aware results, and saved searches. Apply authorization before exposing results/facets/counts/snippets. If semantic/AI search is added later, filter retrieval to authorized records before AI processing.

## 23. API/BACKEND QUALITY

Use validation, appropriate HTTP methods, consistent error handling, authentication/authorization middleware, tenant context, pagination, structured responses, rate limits where appropriate, and logging. Keep business logic out of UI components. No fake APIs, hardcoded success responses, or client-only security.

## 24. FUNCTIONALITY RULE

Every visible button, link, filter, form, dropdown, tab, modal, and action must work and be connected to real backend behavior.

Search searches real records. Filters work. Uploads are real. Progress reflects actual work. Processing status is truthful. Downloads are authorized. Saved datasets persist. Requests create real records. Approvals update records. Invitations work. Settings save. Pagination works. Delete performs a real authorized operation. Charts use real data.

If a feature is not implemented, clearly mark it as unavailable or disabled; do not pretend it works.

## 25. TESTING

Create and run tests for:

Authentication, sessions, unauthorized access.

Tenant isolation across datasets, files, jobs, analytics, members, and requests.

ID/URL/API manipulation and privilege escalation.

Upload allowlist, size, batch, duplicate, corruption, archive safety, processing failures/retries.

Search by title, institute, disease, specialty, keyword, combined filters, pagination, no results, permission-restricted results.

Request, approval, rejection, unauthorized decisions, grants, revocation.

UI validation, empty/loading/error states, responsiveness, navigation, and button behavior.

Fix failures before declaring features complete.

## 26. MILESTONES

0\. Repository audit.

1\. Architecture: tenant model, permissions, schema, search, storage, APIs.

2\. Design system.

3\. Researcher experience.

4\. Institute experience.

5\. File ingestion and processing.

6\. Access requests and permissions.

7\. Analytics, notifications, audit logs.

8\. QA, security, isolation, performance, responsiveness.

9\. Final polish and professional demo readiness.

Work milestone by milestone. Keep the application runnable. Do not generate the entire application in one uncontrolled change.

## 27. ENGINEERING RULES

Inspect before editing.

Preserve working features.

Do not change stack without strong reason.

Avoid unnecessary dependencies.

Never hardcode credentials or commit secrets.

Clearly distinguish seed/demo data from real data.

Never use real patient data for testing.

Never invent dataset metadata.

Do not claim regulatory compliance without verification.

Keep code modular and maintainable.

Use migrations.

Enforce server-side authorization and tenant isolation.

Test before marking features done.

Explain decisions in beginner-friendly language.

Use sensible defaults instead of asking about every small detail.

Ask before destructive operations, major stack changes, cost-incurring choices, or deployment decisions.

Implement, test, review, and improve incrementally.

## 28. RESEARCH

Before major decisions, consult current official documentation and credible references for multi-tenant SaaS, secure uploads, privacy/security, authentication, RBAC, tenant isolation, processing pipelines, search, storage, accessibility, previews, and audit logging.

Prefer official docs, OWASP, NIST, reputable cloud security documentation, and established engineering references. Do not blindly copy tutorials.

Document important decisions: choice, rationale, alternatives, trade-offs, security impact, and future scalability.

## 29. DEFINITION OF DONE

PrivyMed should feel like a serious product that can be demonstrated to healthcare institutes, researchers, engineers, and potential employers.

Researcher side: discover, search, filter, view, save, request access, track status, and download only authorized datasets.

Institute side: manage organization profile and members, bulk upload, organize files and datasets, review metadata, monitor processing, control visibility, manage requests, and view analytics.

Platform: secure multi-tenant architecture, authentication, authorization, catalog, file upload/processing, metadata, search, access requests, team management, analytics, notifications, audit logs, responsive UI, tests, and reliable error handling.

Do not optimize only for a screenshot. Deliver a functional, secure, maintainable product.

## 30. FIRST RESPONSE / STARTING INSTRUCTIONS

First audit the existing repository. Report:

1\. Current stack.

2\. Project structure.

3\. Existing features.

4\. Missing functionality.

5\. Architecture/security risks.

6\. Recommended architecture.

7\. Database changes.

8\. Implementation milestones.

9\. Research references and key decisions.

10\. What you will implement first.

Then begin the safest logical milestone. Do not stop at a plan. Keep changes incremental, run tests, and explain what changed and what I should verify manually.

Build PrivyMed as a fully functional, polished healthcare data discovery and management SaaS—not just a visual mockup.
