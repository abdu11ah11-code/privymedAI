# PrivyMed: security and privacy summary

For hospital IT and ethics committees. Release 1.3.0, detection model v2.0, December 2026. Details: [`THREAT_MODEL.md`](THREAT_MODEL.md), [`WEB.md`](WEB.md), [`RELEASES.md`](RELEASES.md).

## What PrivyMed is

PrivyMed detects and redacts personal identifiers in clinical text: patient and staff names, dates, phone numbers, CNICs, email addresses, record numbers, hospitals, addresses and other places, government, bank, vehicle and device numbers, web addresses, and religion, sect or caste (`CATEGORIES_V2.md`). It replaces each one with a type label (`[PATIENT_1]`), a mask (`█████`) or an invented value.

**It is a research prototype.**
- It has been built and measured on synthetic (invented) text only.
- It is not a certified de-identification tool, and no regulatory compliance is claimed.
- De-identification is not anonymisation. Rare conditions can still point to a person, and PrivyMed does not remove them. Ages, occupations and employers are detected but stay visible unless the institute switches them on.

## Where it runs and what leaves your network

- **Your own server.** It runs as one container (Docker) on any server inside the hospital network that can run Docker. The browser talks only to that server. Pages load no third-party scripts, fonts or trackers: the content security policy allows only the server itself.
- **The model download.** At first start the container downloads its model files (v2.0, 566 MB, and v1.2, 497 MB). By default they come from public Hugging Face repositories. Setting `PRIVYMED_MODEL_V2_URL` and `PRIVYMED_MODEL_URL` points the downloads at a server inside your network instead. Either way, the files are checked against their SHA-256 before use. After that, no outbound connection is needed.
- **NOT IMPLEMENTED: a fully offline installation package.** Planned as launch plan task 3.1.
- **No telemetry.** PrivyMed sends no usage data anywhere.

## What is stored

| Data | Stored? | Where, and for how long |
|---|---|---|
| Text you redact, and its result | **No.** Redaction stores no document text: it is processed in memory and discarded when the response is sent. This is tested on the raw database bytes. | Nowhere |
| Redaction audit | Counts only: who, when, which system and mode, how many entities of each type, the length of the text, and whether it was reviewed | Database, until deleted by the operator |
| Bulk files (`privymed-batch`) | The operator's own output file, plus a counts-only report. An unfinished job also leaves a checkpoint (counts) and, for Excel, a part file of redacted rows. | Where the operator puts them |
| Pilot validation (`privymed-pilot`) | **Yes: the notes the hospital chooses are copied into the pilot folder**, with the annotators' marks. Reports hold counts only. | The hospital's folder, until the hospital deletes it |
| Accounts | Username, email, role. Passwords as Argon2id hashes, never in plain text. | Database |
| Sessions | Random tokens, stored only as hashes. They end after 8 hours, or after 60 minutes idle. | Database |
| Admin actions | Fixed action names and ids, never free text | Database |
| Uploaded dataset files | **Off in hospital deployments** (`PRIVYMED_UPLOADS=0`, set in the Docker image). On the public demo, institutes may upload synthetic datasets, which are stored on disk until deleted. | Demo only |

**Logs** hold the method, path, status, duration and counts. They never hold document text, detected values, file names or usernames of failed sign-ins. A safety layer catches every error and logs only its type, because a raw error message could otherwise contain text from the request.

## Who can do what

- **Five roles,** enforced on the server for every request: owner, administrator, reviewer, researcher and viewer.
- **Isolation between institutes.** Each institute sees only its own users, policy and audit.
- **Institute policy.** The institute sets which entity types are redacted and how. The policy is applied on the server, and names cannot be switched off. A reviewer can remove a detected name during review, and the audit marks those runs.
- **Sign-in required by default.** The Docker image (the hospital install) sets `PRIVYMED_REQUIRE_LOGIN=1`, so the app refuses anonymous use. Only the public demo runs without it.
- **Accounts.** New accounts must replace their temporary password at first sign-in. Failed sign-ins are rate-limited per account and per address, with a growing delay.
- **Web protections.**
  - Cookies are HttpOnly, SameSite=Strict, and Secure over HTTPS (`PRIVYMED_SECURE_COOKIES=1`).
  - Every change needs a CSRF token.
  - Every response carries strict security headers.

## Accuracy, measured and its limits

**Measured, on synthetic text only.** The systems were evaluated once, at Milestone 8, on two frozen test sets: 1,000 notes in familiar formats (test-ID) and 201 notes in unseen styles (test-OOD).

| Detection model v1.0 | Familiar formats (test-ID) | Unseen styles (test-OOD) |
|---|---|---|
| Hybrid (RoBERTa + rules), the app's system: strict F1 | 0.989 | 0.832 |
| Hybrid: personal-identifier characters left visible | 19 of 198,012 | 418 of 36,262 (1.2%) |
| Best single model (DeBERTa): characters left visible | 15 of 198,012 | 354 of 36,262 (1.0%) |

- **Misses are expected.** On text in unseen styles, about 1 in 100 identifier characters stayed visible. A human must review output before it leaves a controlled setting; the app has a review screen for this.
- **How the unseen-styles test was checked.** The 201 notes were written by a local language model. Their annotations were reviewed by Claude (Anthropic) under a written protocol, and the owner checked a random 20 notes by hand (77.7% agreement). This is weaker than independent human annotation, and the results should be read with that in mind.
- **The current model, v2.0, is a different model from the one in the table.** It was measured once on 1,500 held-out synthetic notes in familiar formats (eval-v2, E-020): strict F1 0.976, and 74 of 260,883 identifier characters of the types redacted by default left visible. One rule was added after that run and measured on development data only. **v2.0 has not been measured on unseen styles;** the 1.2% above is v1.0's. The test sets above were used once and are spent. Results on a hospital's real notes are unknown until they are validated there (launch plan task 3.8).
- **Known gaps:**
  - names in Urdu script and Roman Urdu are often missed;
  - one person written several ways gets several label numbers.
- **Speed and memory, measured on a laptop, CPU only, not a server** (8-core AMD Ryzen 7 laptop on mains power; E-014, `reports/eval/v1.1/cpu_benchmark.json`). These are model v1.1. In a later comparison on the same laptop v2.0 was about 2x faster than v1.2 on the CPU and used about 300 MB more memory (`SCALE_BENCHMARK.md`). One note per call:

  | CPU threads | Short notes (about 67 words) per hour | Long notes (about 333 words) per hour |
  |---|---:|---:|
  | 2 (the Docker image's default) | 13,400 | 2,100 |
  | 8 | 32,600 | 5,000 |

  - Hospital notes can be long, so plan with the long-note column. A 333-word note took about 1.7 s with 2 threads (median).
  - Peak memory 736 MB; the model loads in about 1 s.
  - The same setting varied by up to 1.9x between rounds on this laptop. A hospital server will differ; the pilot measures it there.

## Not implemented

- Multi-factor authentication
- Single sign-on
- Email delivery, including self-service password reset (the operator resets passwords)
- Encryption at rest beyond what the server's disk provides
- Backups with a tested restore
- Malware scanning of uploads
- An external penetration test
- A fully offline installer

These are planned for the pilot (launch plan Phase 3) or for the commercial launch (Phase 4: SSO and MFA). Until then, they are the hospital's responsibility or out of scope.

## Questions to settle before a pilot

1. Which server and network zone will run PrivyMed, and who operates it?
2. Will the models be mirrored internally (`PRIVYMED_MODEL_V2_URL`, `PRIVYMED_MODEL_URL`), or downloaded once from Hugging Face?
3. Who reviews redacted output before it is used, and where is that recorded?
4. What ethics approval and data agreement cover the real notes used for validation?
