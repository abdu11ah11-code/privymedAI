# Entity categories v2 (draft, PKLI upgrade P2)

**Status: DRAFT, 2026-12-17, with the owner's decisions of 2026-12-17** (ages and occupation/employer stay visible by default; religion, sect, caste or biradari and ethnicity are hidden). PKLI has not sent its own list of fields to hide yet. This draft follows the PKLI upgrade plan (https://claude.ai/artifact/YZeKVCjEQzejSwSm6PmPXR) and is built to change: each new type can be renamed, merged into another or switched off without retraining the rules, and a change before the v2 data is generated costs nothing. Nothing below is implemented yet.

The kinds of identifier were drafted from the list of identifier kinds in US HIPAA Safe Harbor plus Pakistani formats seen in the synthetic PKLI demo notes. This is a design checklist, not a compliance claim: PrivyMed claims no regulatory compliance.

## Summary

| # | Type | New? | Default | Rule-detectable? | Maps to v1 type |
|---|---|---|---|---|---|
| 1 | PATIENT | v1 | on | no (model) | PATIENT |
| 2 | STAFF | v1 | on | no (model) | STAFF |
| 3 | DATE | v1 | on | partly (numeric formats) | DATE |
| 4 | PHONE | v1 | on | yes | PHONE |
| 5 | EMAIL | v1 | on | yes | EMAIL |
| 6 | CNIC | v1 | on | yes | CNIC |
| 7 | ID | v1, widened | on | partly (prefixed formats) | ID |
| 8 | ADDRESS | v1 | on | no (model) | ADDRESS |
| 9 | HOSPITAL | v1 | on | no (model) | HOSPITAL |
| 10 | AGE | new | **off** | partly (`72 y/o`, `age 91`) | none (not annotated in v1) |
| 11 | GOV_ID | new | on | yes (passport, NICOP, NTN, driving licence) | ID |
| 12 | FINANCIAL | new | on | yes (IBAN, card) / partly (bank account) | ID |
| 13 | VEHICLE | new | on | yes (Pakistani registration plates) | ID |
| 14 | WEB | new | on | yes (URL, IP address) | none |
| 15 | DEVICE_ID | new | on | partly (serials after a cue) | ID |
| 16 | LOCATION | new | on | no (model) | ADDRESS when inside an address, else none |
| 17 | OCCUPATION | new | **off** | no (model) | none |
| 18 | EMPLOYER | new | **off** | no (model) | none (HOSPITAL if a hospital) |
| 19 | GROUP | new | on | partly (closed word lists after cues) | none |

"Off" means detected and scored, but not redacted unless the institute's policy switches it on. Owner decisions (2026-12-17): ages stay visible because researchers need them; occupation and employer stay visible; religion, sect, caste or biradari and ethnicity are hidden (GROUP). The v1 types keep their exact definitions, so v1 gold, v1 metrics and the shipped model v1.2 stay valid.

**Decision proposed: no separate HEALTH_ID type.** Sehat card numbers, health-insurance numbers, transplant-registry numbers and donor IDs are record identifiers like an MRN, look alike (prefixed digit strings), and are redacted the same way, so they stay **ID**. A separate type would split one pattern across two labels and cost model accuracy for no redaction benefit. If PKLI needs them counted apart, a sub-label (`ID/health`) in the generator's `fmt` field can report them without a new model label.

## New types

### AGE
- **Definition:** a person's age, in years, months or days, in any form: `72 years`, `72-year-old`, `72 y/o`, `72Y`, `aged 91`, `age: 91`, `3 months old` (infant), `baba ji 95 saal ke` (Roman Urdu).
- **Exclude:** durations that are not an age (`for 3 years`, `3 years ago`), gestational age, dose and lab numbers, "adult", "elderly".
- **Boundary:** the number (`72` in `72-year-old`, `72 y/o`, `Age/Sex: 72/M`); the unit is context, as a field label is for ID. Exception: letters glued to the number (`72M`, `45y`) are one token and stay inside the span.
- **Policy (owner decision 2026-12-17):** off by default, because researchers need ages. Every age is still annotated and detected, so an institute can switch AGE on. Recommendation, not implemented: very high ages (over 89) are rare and so more identifying than other ages; a later option could hide only those (the US HIPAA Safe Harbor list uses the same cut-off; no compliance claim).
- **Rules:** numeric patterns after cues (`age`, `aged`, `y/o`, `years old`, `saal`) are rule-detectable; ages in free narrative need the model.

### GOV_ID
- **Definition:** government identity and registration numbers other than the CNIC: passport, NICOP, B-form (child registration, same 13-digit shape as the CNIC), driving licence, NTN (tax number), POC.
- **Examples (synthetic):** passport `AB1234567`; NICOP `61101-1234567-1`; NTN `1234567-8`; driving licence `LHR-12345-2019`.
- **Boundary:** the number only, not its label (`Passport No:` is a label). Same prefix rule as ID: joined by `-` or `#` is part of the number; joined by `:` or `=` is a label.
- **CNIC vs NICOP vs B-form:** all three share the 5-7-1 digit shape. The type is decided by the cue word before it (`NICOP`, `B-form`); with no cue, a 5-7-1 number stays **CNIC**.

### FINANCIAL
- **Definition:** bank account numbers, IBANs, payment card numbers, cheque numbers, mobile-wallet account numbers (JazzCash, Easypaisa) when shown as an account.
- **Examples (synthetic, invalid check digits on purpose):** IBAN `PK00 TEST 0000 0012 3456 7890`; card `4000 0000 0000 0000`; account `0012-3456789-01`.
- **Exclude:** amounts of money (`Rs. 25,000`), bill numbers that identify the visit, not the person (ID).
- **Rules:** IBAN and card formats are rule-detectable; bare account numbers need a cue (`A/C`, `account no`).

### VEHICLE
- **Definition:** vehicle registration numbers.
- **Examples (synthetic):** `LEA-1234`, `LEB 22 1234`, `ICT-567`, `KHI-2345`.
- **Rules:** Pakistani plate shapes are rule-detectable; ambiguous short codes need a cue (`vehicle`, `car no`, `gari`).

### WEB
- **Definition:** URLs and IP addresses that can point to a person or their records.
- **Examples:** `https://example.org/patient/12345`, `192.0.2.15`, `2001:db8::15`.
- **Exclude:** the generic site of a public body used as a reference (`www.who.int`)? **Open question for PKLI**; proposed: annotate every URL (simpler, safer), the policy can keep generic ones.
- **Rules:** fully rule-detectable.

### DEVICE_ID
- **Definition:** serial numbers of devices linked to the patient: pacemaker, ICD, insulin pump, cochlear implant, dialysis machine assigned to a home patient, CGM sensor.
- **Examples (synthetic):** `SN: PM-2024-88123`, `Medtronic serial RNA123456H`.
- **Exclude:** model names (`Azure XT DR`), lot numbers of drugs.
- **Rules:** only after a cue (`serial`, `S/N`, `device ID`); otherwise model.

### LOCATION
- **Definition:** a place smaller than a country that is **not** part of a full address: city, town, village or Chak, tehsil, district, neighbourhood, postal code. `referred from Okara`, `resident of Chak 45/12-L`, `from Tehsil Depalpur`.
- **Why:** v1 ADDRESS deliberately excludes a city mentioned alone. In transplant and referral notes the home village plus age and diagnosis can single a person out, so PKLI's plan lists villages, tehsils and districts.
- **Boundary with ADDRESS:** inside a full address (house, street, then city) the whole address stays **ADDRESS**, as in v1. LOCATION only covers places outside an address. Country names are not annotated.
- **Exclude:** hospital names (HOSPITAL), "the village", "in the city".
- **Rules:** model (a gazetteer can help but would leak test names; see rule 3 of CLAUDE.md).

### GROUP (on by default)
- **Definition:** a person's religion, sect, caste or biradari, tribe, or ethnicity: `Christian`, `Ahmadi`, `Shia`, `Sunni`, `Hindu`, `Sikh`, `Arain`, `Jatt`, `Rajput`, `Syed` (as a caste), `Pathan`, `Baloch`, `Hazara`.
- **Why:** owner decision 2026-12-17: hide. In a small community these words narrow a patient down and can expose them to discrimination.
- **Boundary with names:** a caste or biradari word that is **part of a person's name** stays inside the PATIENT or STAFF span (`Muhammad Ali Arain` is one PATIENT span; `Syed Hassan Raza` is one name). GROUP covers the word only where it describes a person outside their name (`patient is Arain by caste`, `family belongs to the Hazara community`, `Christian, requests chaplain`).
- **Exclude:** language spoken (`Punjabi-speaking`) unless used as an ethnicity of the person; religious words not about a person (`Ramadan`, `Eid holidays`); nationality (not annotated).
- **Rules:** closed word lists after cues (`religion:`, `caste:`, `by caste`, `community`) are rule-detectable; free narrative needs the model. Cue words must come from train/dev text (CLAUDE.md rule 3).

### OCCUPATION (off by default)
- **Definition:** a person's job or role in society: `farmer`, `school teacher`, `rickshaw driver`, `army officer`, `MPA`.
- **Exclude:** clinical roles of staff in the note (`consultant`, `nurse`) and patient states (`housewife`? **open: PKLI to decide**).
- **Why off:** owner decision 2026-12-17: keep visible. Common occupations rarely identify; an institute can switch the type on.

### EMPLOYER (off by default)
- **Definition:** a named organisation a person works for: `WAPDA`, `Punjab Police`, `ABC Textiles`.
- **Boundary with HOSPITAL:** a hospital, clinic or lab is always HOSPITAL, even as an employer.

## Unchanged: people

Donors, guardians and relatives remain **PATIENT**, as in v1. Guardian lines `S/O`, `D/O`, `W/O`, `C/O` ("son of", "daughter of", "wife of", "care of"): the cue is not part of the span, the name after it is PATIENT (`Ali Raza S/O Muhammad Raza`: two PATIENT spans). Urdu-script and Roman-Urdu names are PATIENT or STAFF like any other name (launch plan 4.5).

## Mapping v2 to v1 (for comparable metrics)

To compare a v2 system with the v1 numbers, map each v2 span to v1 and drop the rest:

- AGE, WEB, OCCUPATION, EMPLOYER, GROUP: dropped (not annotated in v1);
- GOV_ID, FINANCIAL, VEHICLE, DEVICE_ID: become ID;
- LOCATION: dropped (v1 annotated places only inside an address, and those are ADDRESS in v2 too);
- the 9 v1 types: unchanged.

The v1 dev set can then be scored with a v2 model through this mapping. The spent v1 test sets are not run again (launch plan rule 2).

## Open questions for PKLI

1. Their official list of fields to hide, and the 2 to 3 approved notes (later, under P4).
2. Generic public URLs: redact or keep? (Proposed: annotate every URL; personal or record URLs and all IP addresses redacted; a hospital's public website could be kept by policy.)
3. Do Sehat card, insurance and transplant-registry numbers need to be counted apart from MRNs?

Decided by the owner on 2026-12-17: ages visible (AGE off by default); occupation and employer visible (off by default); religion, sect, caste or biradari and ethnicity hidden (GROUP, on by default).
