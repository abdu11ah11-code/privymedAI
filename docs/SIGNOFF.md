# Checking a job and signing for it with `privymed-signoff`

After a bulk job, a person checks a random sample of the output and signs. The result is a certificate that names the exact file, the model version, the settings, what was found, who checked and when.

It records a check. It is **not** a digital signature, **not** a legal or regulatory certificate, and it does not state that the data are anonymous. Research prototype for synthetic text.

```powershell
uv run --no-sync privymed-signoff review --output out.csv --reviewer "A. Reviewer" --sample 100
uv run --no-sync privymed-signoff verify --output out.csv --certificate out.csv.certificate.json
```

`--output` is a file from `privymed-batch` or a folder from `privymed-docs`. The page opens at http://127.0.0.1:8020/, on this computer only.

1. For each sampled record, tick what could still identify a person, or press Enter if nothing could. The original is not needed: what was missed is visible in the output.
2. Answers are saved in `<output>.review.json` after each record, as record numbers and types without any text. You can stop and continue; the sample stays the same.
3. After the last record, confirm the statement and sign. `<output>.certificate.json` and `.certificate.md` are written. A signed review cannot be changed.

**Acceptance limit.** `--accept N` is the most records with a finding you will accept. It is 0 unless you set it, and it is fixed when the review begins, so it cannot be moved after seeing the result. Above it the certificate says NOT APPROVED.

**Invented values and shifted dates.** In such a job a missed name looks like an invented one, so nobody can check it by looking. Run the same input once more in label mode, with the same system and column policy, and pass it as `--check-copy`. The reviewer reads the copy. Its settings and counts must match the job, and the certificate names both files.

**How large a sample.** The certificate gives the share of records that may still hold something, as a 95% upper limit. With no finding:

| Records checked | Up to |
|---:|---:|
| 50 | 5.8% |
| 100 | 3.0% |
| 300 | 1.0% |
| 1,000 | 0.3% |

**Verify** compares the SHA-256 of the output with the certificate. Any change to the file, even one character, makes it fail. Someone who can edit both files can still fake a certificate: keep a copy of the certificate where the data cannot be changed.
