# PrivyMed: brief for legal advice (launch plan task 2.7)

Draft for the owner to edit and send. It gives a lawyer the facts needed to advise; it does not state what the law requires.

## 1. Who we are and what we ask

PrivyMed is a small software business in Pakistan. Company registration with the SECP is pending. We want to run a first, free pilot with a teaching hospital or research office, and later sell the software to hospitals.

We ask for advice and drafting on:

1. **Company registration** with the SECP: the right company form for a small software business.
2. **Terms of use** for the public demo website.
3. **Privacy policy** for the public demo and for hospital installations.
4. **Data processing agreement**, or whatever the right instrument is under Pakistani law, for work on a hospital's notes.
5. **Pilot agreement** with a hospital: scope, confidentiality, access to notes, results and publication, ending the pilot.
6. **Liability and insurance:** how to limit liability for identifiers the software misses, and which insurance to hold.

## 2. What the software does

PrivyMed finds personal identifiers in clinical text and replaces them, for example a patient's name with `[PATIENT_1]`. It handles names, dates, phone numbers, CNICs, email addresses, record numbers, hospitals and addresses.

**It is not perfect, and we say so.**
- In our one final test, on synthetic notes written in styles the system had not seen, about 1% of identifier characters stayed visible. These were invented notes, not real patient data.
- A person must review every output before it is used outside a controlled setting.
- We make no claim of regulatory compliance or certification.
- De-identified text is not anonymous: ages, rare conditions and small places can still point to a person.

## 3. How data flows in a hospital installation

- **Where it runs:** the software runs on the hospital's own server, inside its network. Notes are not sent to PrivyMed or to anyone else. The software sends no usage data anywhere.
- **What is stored:** redaction stores no document text. It is processed in memory and discarded. The software keeps an audit of counts only: who redacted, when, and how many identifiers of each type. Uploading files is switched off in hospital installations.
- **The model download:** at first start the software downloads its model files (about 500 MB) from a public repository, or from a server inside the hospital. After that it needs no outbound connection.
- **Accounts:** the hospital's administrators control the accounts and the redaction policy.
- **The code and the model are public** under the MIT licence (code on GitHub, model on Hugging Face).

## 4. The pilot, and where PrivyMed staff see real data

The pilot proposal (`docs/pilot/PILOT_PROPOSAL.md`) describes a free 6-week pilot on about 200 real notes:
- The hospital's annotators mark identifiers by hand.
- The notes are split into about 100 for development and about 100 locked away for one final measurement.

**This is the point that needs the most care.** In week 5, PrivyMed staff study errors on the development notes, on the hospital's premises or through access the hospital controls. **PrivyMed staff will therefore see real patient notes.** The agreements must cover:
- who may see them;
- where they may see them, and how;
- confidentiality during and after the pilot;
- that no copy leaves the hospital;
- what happens if a PrivyMed staff member sees a patient they know.

## 5. Questions for the lawyer

**Key question: the licence.** The code and model are public under MIT. Should future versions stay MIT, with the business being services, support, validation and paid add-ons? Or should new code move to another licence, for example AGPL or a source-available licence? What does MIT mean for liability, and for what we can sell?

1. Which Pakistani laws, regulations and draft laws apply to processing patient notes for this purpose, and to us as the software supplier?
2. In the pilot, which role does PrivyMed have in law, and which does the hospital have? Does that role change when PrivyMed staff look at real notes?
3. What must the pilot agreement say about confidentiality, access to notes on site, and ending the pilot?
4. Does the hospital's ethics approval, or a waiver, cover PrivyMed staff seeing the notes, or is something more needed from us?
5. How can we limit liability for identifiers the software misses, given that we tell users a person must review every output? What is reasonable for a free pilot, and later for a paid licence?
6. Which insurance should we hold (for example professional indemnity, cyber), and from when?
7. Can we use a summary of the pilot results that does not name the hospital as a reference, and how should the agreement word that?
8. What must the terms and privacy policy of the public demo say? It runs on synthetic text in the visitor's browser and asks visitors not to enter real patient data.
9. Is there anything in our public wording (website, product sheet) that creates a risk we should change?

## 6. Documents attached

- Security and privacy summary (`docs/SECURITY_SUMMARY.md`)
- Pilot proposal (`docs/pilot/PILOT_PROPOSAL.md`)
- Product sheet (`docs/pilot/PRODUCT_SHEET.md`)
- Threat model, for technical detail (`docs/THREAT_MODEL.md`)

**Contact:** PrivyMed (company registration pending). Muhammad Abdullah, muhammadabduah26@gmail.com, +92 318 6134396
