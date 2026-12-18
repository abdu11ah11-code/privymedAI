"""v2 template families (PKLI P2): 16 families in 4 document types, 4 families each, so the
family-level split can hold out two families per type (one dev, one held-out eval). They
carry the v2 entity types (``docs/CATEGORIES_V2.md``); the v1 families also contribute AGE
and LOCATION when rendered with the v2 schema. Same authoring rules as ``families.py``.
Every value is synthetic (``entities_v2``)."""

from __future__ import annotations

from privymed.data_generation.engine import Section as S
from privymed.data_generation.engine import TemplateFamily as F

# ============================================================================ transplant work-up
TX_DONOR_FORM = F(
    "tx_donor_form",
    "transplant_workup",
    (
        S(("{hospital} - Living Donor Evaluation", "LIVING RELATED DONOR WORK-UP | {hospital}")),
        S(("Recipient: {patient.name}  MRN: {patient.mrn}  Age: {age}",)),
        S(
            (
                "Donor: {relative.name} ({relative.relation})\nDonor CNIC: {relative.cnic}\nDonor occupation: {occupation}",
                "Donor name: {relative.name}\nRelation to recipient: {relative.relation}\nNICOP: {nicop}\nWorks as: {occupation}",
            )
        ),
        S(("Religion: {religion}   Caste: {caste}", "Religion/Sect: {religion} / {sect}"), p=0.8),
        S(("Residence: {village}, Tehsil {tehsil}, District {district}",)),
        S(("Evaluated by Dr. {staff1.name} on {date.visit}",)),
    ),
)

TX_DONOR_PROSE = F(
    "tx_donor_prose",
    "transplant_workup",
    (
        S(
            (
                "{relative.name}, the {relative.relation} of {patient.name}, has volunteered as a kidney donor.",
                "The proposed donor, {relative.name}, is the {relative.relation} of our patient {patient.name}.",
            )
        ),
        S(
            (
                "The family belongs to the {caste} biradari and lives in {village}, district {district}.",
                "They are {ethnicity} and come from {village} near {city}.",
            )
        ),
        S(("The donor works as {occupation}[[ with {employer}|]] and holds passport {passport}.",)),
        S(("Ethics committee review is set for {date.followup} at {hospital}.",)),
        S(("Dr. {staff1.name:initial_last}, Transplant Coordinator",)),
    ),
    sep=" ",
)

TX_SOCIAL = F(
    "tx_social",
    "transplant_workup",
    (
        S(("SOCIAL WORK ASSESSMENT - TRANSPLANT PROGRAMME",)),
        S(("Patient: {patient.name}, {age} years, MRN {patient.mrn}",)),
        S(
            (
                "- Occupation: {occupation}\n- Employer: {employer}\n- Religion: {religion}",
                "- Works as {occupation} at {employer}\n- Community: {ethnicity}",
            )
        ),
        S(("- Home: {village}, Tehsil {tehsil}\n- Travel: owns motorbike {vehicle}",)),
        S(("- Support: {relative.relation} {relative.name}, {relative.phone}",)),
        S(("Assessed by {staff1.name} (Social Worker), {date.visit}",)),
    ),
)

TX_REGISTRY = F(
    "tx_registry",
    "transplant_workup",
    (
        S(("Transplant Registry Entry", "TRANSPLANT REGISTRY | {hospital}")),
        S(("Registry no: {patient.mrn}   Recipient: {patient.name:upper}   Age {age}",)),
        S(
            (
                "Donor: {relative.name}, {relative.relation}, aged {age2}, B-form {bform}",
                "Donor: {relative.name}, {relative.relation}, aged {age2}, CNIC {relative.cnic}",
            )
        ),
        S(("Donor ethnicity: {ethnicity}; sect: {sect}",), p=0.7),
        S(("Transplant date: {date.admit}; surgeon Dr. {staff1.name:last_only}",)),
        S(("Follow-up portal: {url}",), p=0.6),
    ),
)

# ============================================================================ billing and insurance
BILL_RECEIPT = F(
    "bill_receipt",
    "billing",
    (
        S(("{hospital}\nPAYMENT RECEIPT", "Receipt | {hospital} Accounts")),
        S(("Patient: {patient.name}  MRN: {patient.mrn}",)),
        S(
            (
                "Date: {date.discharge}   Paid by card {card}",
                "Date: {date.discharge}   Paid from account {account}",
                "Date: {date.discharge}   Paid via mobile wallet {wallet}",
            )
        ),
        S(("Payer NTN: {ntn}",), p=0.5),
        S(("View online: {url}",), p=0.5),
        S(("Cashier: {staff1.name:first_only}",)),
    ),
)

BILL_CLAIM = F(
    "bill_claim",
    "billing",
    (
        S(("SEHAT CARD / HEALTH INSURANCE CLAIM",)),
        S(("Beneficiary: {patient.name}\nCNIC: {patient.cnic}\nCard no: {patient.mrn}",)),
        S(("Employer: {employer}\nDesignation: {occupation}",)),
        S(("Admission {date.admit} to {date.discharge} at {hospital}",)),
        S(("Refund to IBAN {iban}",)),
        S(("Contact: {patient.phone}, {patient.email}",), p=0.7),
    ),
)

BILL_REFUND = F(
    "bill_refund",
    "billing",
    (
        S(("To: Accounts Office, {hospital}",)),
        S(
            (
                "I, {patient.name} (CNIC {patient.cnic}), request a refund of the advance paid on {date.admit}.",
                "Please refund the deposit of my {relative.relation}, {patient.name}, paid on {date.admit}.",
            )
        ),
        S(("Kindly transfer it to account {account} or IBAN {iban}.",)),
        S(("I work as {occupation} and can be reached on {patient.phone}.",), p=0.6),
        S(("Signed: {relative.name}", "Regards, {patient.name:full}")),
    ),
    sep="\n\n",
)

BILL_ESTIMATE = F(
    "bill_estimate",
    "billing",
    (
        S(("Cost Estimate - {hospital}",)),
        S(("Patient: {patient.name:last_first}, {age}{sex_short}, from {district}",)),
        S(("Procedure planned on {date.followup} by Dr. {staff1.name}",)),
        S(("Sponsor: {employer} (employee {patient.mrn})", "Self-paying; payer NTN {ntn}")),
        S(("Pay online at {url} or by card {card}",)),
    ),
)

# ============================================================================ devices and telehealth
DEV_PACEMAKER = F(
    "dev_pacemaker",
    "device_telehealth",
    (
        S(("DEVICE CLINIC - {hospital}", "Pacemaker Follow-up | {hospital}")),
        S(("Patient: {patient.name}, {age} y, MRN {patient.mrn}",)),
        S(("Device: Dual-chamber pacemaker, serial {device}\nImplanted: {date.admit}",)),
        S(("Remote monitor IP {ip}; transmissions normal.",), p=0.6),
        S(("Next check {date.followup}. Dr. {staff1.name}",)),
    ),
)

DEV_TELEHEALTH = F(
    "dev_telehealth",
    "device_telehealth",
    (
        S(("Telehealth consultation on {date.visit} at {time}",)),
        S(
            (
                "{patient.name} joined from {city} via {url}.",
                "Video link {url} was sent to {patient.name} at {patient.email}.",
            )
        ),
        S(("Connection logged from IP address {ip}.",)),
        S(
            (
                "{patient.subj_cap} reports {complaint}. Glucose meter serial {device} readings reviewed.",
            )
        ),
        S(("Dr. {staff1.name:initial_last}",)),
    ),
    sep=" ",
)

DEV_HOME = F(
    "dev_home",
    "device_telehealth",
    (
        S(("Home Equipment Issue Note",)),
        S(("Patient: {patient.name}\nAddress: {patient.address}\nPhone: {patient.phone}",)),
        S(("Equipment: home dialysis machine, serial {device}\nIssued: {date.visit}",)),
        S(("Delivered by van {vehicle} to {village}.",), p=0.7),
        S(("Technician: {staff2.name}; supervising nephrologist Dr. {staff1.name:last_only}",)),
    ),
)

DEV_PORTAL = F(
    "dev_portal",
    "device_telehealth",
    (
        S(("Patient portal registration - {hospital}",)),
        S(("Name: {patient.name}  DOB: {patient.dob}  Age: {age}",)),
        S(("Login link: {url}\nRegistered from IP {ip}",)),
        S(("Linked device: insulin pump {device}",), p=0.7),
        S(("Email: {patient.email}",)),
    ),
)

# ============================================================================ medico-legal and transport
MLC_REPORT = F(
    "mlc_report",
    "medicolegal",
    (
        S(("MEDICO-LEGAL CERTIFICATE - {hospital}",)),
        S(("Injured: {patient.name}, {age} years, CNIC {patient.cnic}",)),
        S(
            (
                "Brought by Rescue 1122 after a road accident near {village}, Tehsil {tehsil}.",
                "Road traffic accident on the {district} bypass.",
            )
        ),
        S(("Vehicle involved: {vehicle}; driving licence {licence}",)),
        S(("Occupation: {occupation}",), p=0.7),
        S(("Examined by Dr. {staff1.name} on {date.admit}",)),
    ),
)

MLC_AMBULANCE = F(
    "mlc_ambulance",
    "medicolegal",
    (
        S(("AMBULANCE LOG",)),
        S(("Date {date.admit}  Ambulance {vehicle}",)),
        S(("Pickup: {village}, district {district}. Patient {patient.name}, about {age}.",)),
        S(("Escort: {relative.name} ({relative.relation}), {relative.phone}",)),
        S(("Handed over at {hospital} to {staff1.name}",)),
    ),
)

MLC_FITNESS = F(
    "mlc_fitness",
    "medicolegal",
    (
        S(("MEDICAL FITNESS CERTIFICATE",)),
        S(
            (
                "Certified that {patient.name}, aged {age}, holder of driving licence {licence}, is fit to drive.",
                "Certified that {patient.name}, aged {age}, employed as {occupation} with {employer}, is fit for duty.",
            )
        ),
        S(("CNIC: {patient.cnic}   Passport: {passport}",), p=0.6),
        S(("Examined at {hospital} on {date.visit}.\n\nDr. {staff1.name}, {staff1.credential}",)),
    ),
    sep="\n",
)

MLC_POLICE = F(
    "mlc_police",
    "medicolegal",
    (
        S(("To: SHO, Police Station {tehsil}",)),
        S(
            (
                "This is to inform that {patient.name} S/O {relative.name}, resident of {village}, was brought to {hospital} on {date.admit}.",
                "Patient {patient.name}, a {ethnicity} {occupation} from {district}, was received on {date.admit}.",
            )
        ),
        S(("The motorcycle {vehicle} was handed to the family.",), p=0.7),
        S(("Medical officer: Dr. {staff1.name:initial_last}",)),
    ),
    sep="\n\n",
)

FAMILIES_V2: tuple[F, ...] = (
    TX_DONOR_FORM, TX_DONOR_PROSE, TX_SOCIAL, TX_REGISTRY,
    BILL_RECEIPT, BILL_CLAIM, BILL_REFUND, BILL_ESTIMATE,
    DEV_PACEMAKER, DEV_TELEHEALTH, DEV_HOME, DEV_PORTAL,
    MLC_REPORT, MLC_AMBULANCE, MLC_FITNESS, MLC_POLICE,
)  # fmt: skip
