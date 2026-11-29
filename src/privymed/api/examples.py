"""Synthetic example notes for the web app (Milestone 10).

Written by hand for the demo: every name, number and address is invented, and none of
the text is taken from the benchmark data (train, dev or test).
"""

from __future__ import annotations

EXAMPLES: list[dict[str, str]] = [
    {
        "id": "discharge",
        "title": "Discharge summary",
        "text": (
            "DISCHARGE SUMMARY\n"
            "Patient: Hamza Qureshi    MRN: KHI-22-04871\n"
            "DOB: 14/08/1979    CNIC: 42101-5523817-9\n"
            "Admitted 02/03/2025 to Indus Valley Teaching Hospital under Dr. Mariam Siddiqui.\n"
            "Presented with chest pain; troponin negative x2. Discharged on aspirin.\n"
            "Follow-up in cardiology clinic on 16 March 2025. Contact: 0321-7784512.\n"
        ),
    },
    {
        "id": "referral",
        "title": "Referral letter",
        "text": (
            "Dear Dr. Oliver Bennett,\n\n"
            "I am referring Mrs. Ayla Hussain (date of birth 3 May 1962) for assessment of "
            "progressive knee pain. She lives at House 27, Street 9, Satellite Town, "
            "Rawalpindi and can be reached on +92 51 4471 2290 or ayla.hussain62@mailbox.pk.\n\n"
            "Kind regards,\nDr. Sana Iqbal, Margalla Family Clinic\n"
        ),
    },
    {
        "id": "sms",
        "title": "Appointment SMS",
        "text": (
            "Reminder: Bilal Ahmed, your physiotherapy appointment is on 21/11/2025 at "
            "10:30 at Riverside Health Centre. Reply Y to confirm or call 0300-5512094."
        ),
    },
]
