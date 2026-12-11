# PrivyMed: outreach pack for the first pilot meeting (launch plan task 2.8)

Draft for the owner to edit. The hospitals, names and contacts are the owner's to choose and fill in.

## 1. Targets

| # | Hospital or research office | Contact person and role | How we reach them | Status |
|---|---|---|---|---|
| 1 | Aga Khan University (AKU), CITRIC Health Data Science Centre | Dr Zainab Samad, Director, CITRIC Health Data Science Centre | datascience@aku.edu | Emailed 9-Dec-2026; no reply yet. Follow-up due 18-Dec-2026 |
| 2 | Shifa International Hospital, Shifa Clinical Research Center | Prof. Dr. Maimoona Siddiqui, Director, Shifa Clinical Research Center | scrc@shifa.com.pk | Emailed 9-Dec-2026; no reply yet. Follow-up due 18-Dec-2026 |
| 3 | Dow University of Health Sciences (DUHS), ORIC | ORIC office | oric@duhs.edu.pk | Emailed 9-Dec-2026; no reply yet. Follow-up due 18-Dec-2026 |
| 4 | Pakistan Kidney and Liver Institute (PKLI), IRB | IRB Secretary, Research Department | pkli.irb@pkli.org.pk | Emailed 9-Dec-2026. Replied 10-Dec-2026: they will discuss and update on a meeting. Thank-you reply sent 11-Dec-2026; waiting for a meeting date. No meeting or pilot agreement yet |
| 5 | Shaukat Khanum Memorial Cancer Hospital and Research Centre (SKMCH&RC), Clinical Research | Clinical research office | crc3@skm.org.pk, cc contact@skm.org.pk | First email to crc@skm.org.pk (9-Dec-2026) bounced (inactive address). Resent 11-Dec-2026 to crc3@skm.org.pk, cc contact@skm.org.pk; delivered, no reply yet |
| 6 | Ziauddin University, ORIC | ORIC office | oric@zu.edu.pk | Emailed 11-Dec-2026; no reply yet |
| 7 | National University of Medical Sciences (NUMS), ORIC | ORIC office | oric@numspak.edu.pk, cc manageroric@numspak.edu.pk | Emailed 11-Dec-2026; no reply yet |
| 8 | Khyber Medical University (KMU), ORIC | ORIC office | oric@kmu.edu.pk | Emailed 11-Dec-2026; no reply yet |
| 9 | Riphah International University, ORIC | ORIC office | oric@riphah.edu.pk | Emailed 11-Dec-2026; no reply yet |
| 10 | Rawalpindi Medical University (RMU), ORIC | ORIC office | oric@rmur.edu.pk | Emailed 11-Dec-2026; no reply yet |
| 11 | King Edward Medical University (KEMU) | General office | info@kemu.edu.pk | Emailed 11-Dec-2026. Auto-reply: forwarded to the appropriate section |
| 12 | National Bioethics Committee for Research (NBC-R) | Committee office | nbcpakistan@nih.org.pk | Emailed 11-Dec-2026; no reply yet |

No bounces apart from SKMCH&RC's first address. Next: follow-ups to AKU, Shifa and DUHS on 18-Dec-2026. No meeting or pilot agreement yet, so Gate 2 stays open.

LinkedIn and X update posts published 11-Dec-2026 (no institutions named).

Good first contacts are a research office, an ethics committee secretary, a department head who runs research projects, or the IT head.

## 2. First email

**Subject:** Removing patient identifiers from clinical notes, on your own server — 20-minute demo?

Dear [name],

I am building PrivyMed, software that finds and redacts personal identifiers in clinical notes: patient and staff names, CNICs, phone numbers, dates, addresses and record numbers. It runs on the hospital's own server, so notes never leave your network, and redaction stores no document text.

It is built for Pakistani clinical text and has been tested on synthetic notes only. The next step is to measure it on real notes, inside a hospital, under your control. I am offering a free six-week pilot, measured against your own annotators.

Could I show you a 20-minute demo on synthetic notes? A public version runs in the browser here: https://huggingface.co/spaces/faceabdu11aahh/privymed

Kind regards,
Muhammad Abdullah, PrivyMed, +92 318 6134396

## 3. One-paragraph summary (for a research office or committee)

PrivyMed detects and redacts personal identifiers in clinical text: names, CNICs, phone numbers, dates, addresses, record numbers and hospitals. It runs inside the hospital's network, and a person reviews every output before release. In its one final test, on synthetic notes written in unseen styles, it left about 1% of identifier characters visible. That is why review is built in. It has not yet been validated on real notes. We propose a free six-week pilot:
- about 200 notes, annotated by the hospital;
- half used to correct errors, half locked away and measured once at the end;
- a written validation report for the hospital.

It is not a certified de-identification tool, and no regulatory compliance is claimed.

## 4. The meeting

**Bring:** the product sheet, the security summary, the pilot proposal, and the demo (`docs/pilot/DEMO_SCRIPT.md`). Use synthetic notes only, never real ones.

**Ask:**
1. What would you use de-identified notes for: research, audit, teaching, or sharing with a partner?
2. Which note types (discharge summaries, referral letters, lab reports), and how many a month?
3. Are the notes typed or scanned? Is any of them in Urdu or Roman Urdu? *Urdu-script and Roman-Urdu names are a known weakness; say so.*
4. Who must approve a pilot: the ethics committee, IT, legal, or the department?
5. Could IT provide a server or virtual machine inside the network? (Suggested starting point: 4 CPU cores, 4 GB memory, 5 GB disk.)
6. Who could annotate about 200 notes, and over what time?
7. What result would make you want to continue after the pilot?

**Do not:**
- promise accuracy on real notes;
- call the output anonymous;
- claim compliance with any regulation.

**After the meeting:** send a thank-you email within a day, with the pilot proposal and security summary attached and the next step named, for example "a call with your IT head next week".

## 5. Follow-up email (no reply after a week)

**Subject:** Re: Removing patient identifiers from clinical notes

Dear [name],

I am following up on my note about PrivyMed. If a pilot is not a priority now, a 20-minute look at the demo would still help me learn what your team needs. Would [two dates] suit you?

Kind regards,
Muhammad Abdullah
