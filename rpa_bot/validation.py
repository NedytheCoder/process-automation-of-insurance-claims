# This file is for the bot's validation. It contains the 8 rules that the bot will use to validate the FNOL submission before it is added to the claims register.

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime

required_fields = ["submission_id", "policy_no", "claimant_name", "vehicle_reg", "incident_date", "received_at", "description", "estimate_eur"]

own_damage_terms = ("fire", "stolen", "theft", "storm", "vandal", "ditch", "deer", "windscreen", "kerb", "trolley")

max_number_of_delay_days = 30

@dataclass
class RuleFailure:
    code: str
    message: str

@dataclass
class ValidationResult:
    submission_id: str
    passed: bool
    failures: list[RuleFailure] = field(default_factory=list)
    policy: dict | None = None
    excess_eur: int | None = None

    @property
    def codes(self):
        return [f.code for f in self.failures]

    @property
    def summary(self):
        if self.passed:
            return "VALID"
        return "; ".join(f"{f.code}: {f.message}" for f in self.failures)

def norm_reg(value):
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())       

def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None

def to_float(value):
    text = str(value or "").strip().replace(",", "").replace("€", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None

def validate(submission, conn):
    sub_id = str(submission.get("submission_id", "")).strip()
    result = ValidationResult(submission_id=sub_id, passed=True)

    def fail(code, message):
        result.passed = False
        result.failures.append(RuleFailure(code, message))

    # Rule 6 to check if mandatory fields are supplied
    missing = [f for f in required_fields if str(submission.get(f, "")).strip() in ("", "None")]
    if missing:
        fail("MISSING_MANDATORY", f"required field(s) not supplied: {', '.join(missing)}")

    # Rule 5 check if incident date and received date make sense (incident date not after received date, and not more than 30 days before received date)
    incident = parse_date(submission.get("incident_date"))
    received = parse_date(submission.get("received_at"))
    if incident is None:
        fail("INCIDENT_DATE_INVALID", "incident date missing or unparseable")
    elif received is not None:
        if incident > received:
            fail("INCIDENT_DATE_INVALID", f"incident date {incident} is after the date reported {received}")
        elif (received - incident).days > max_number_of_delay_days:
            fail("INCIDENT_DATE_INVALID", f"reported {(received - incident).days} days after the incident, " f"exceeding the {max_number_of_delay_days}-day notification condition")

    # Rule 1 check if policy number exists in the policy system because if there's no policy number, there's no point in checking the other rules
    policy_no = str(submission.get("policy_no", "")).strip()
    row = conn.execute("SELECT * FROM policies WHERE policy_no = ?", (policy_no,)).fetchone()
    if row is None:
        fail("POLICY_NOT_FOUND", f"policy {policy_no or '(blank)'} does not exist on the policy system")
        return result

    policy = dict(row)
    result.policy = policy
    result.excess_eur = policy["excess_eur"]

    # Rule 2 check for if the policy is active or not
    if policy["status"] != "Active":
        fail("POLICY_NOT_ACTIVE", f"policy status is {policy['status']}, not Active")

    # Rule 3 check if the incident date is within the policy period or otherwise
    start = parse_date(policy["start_date"])
    end = parse_date(policy["end_date"])
    if incident and start and end and not (start <= incident <= end):
        fail("POLICY_NOT_IN_FORCE", f"incident date {incident} falls outside the period of cover {start} to {end}")

    # Rule 4 check if the vehicle registration matches the policy
    submitted_reg = norm_reg(submission.get("vehicle_reg"))
    policy_reg = norm_reg(policy["vehicle_reg"])
    if submitted_reg and policy_reg and submitted_reg != policy_reg:
        fail("REG_MISMATCH", f"registration {submission.get('vehicle_reg')} does not match the insured vehicle {policy['vehicle_reg']}")

    # Rule 7 check if the policy cover type excludes the loss claimed
    third_party = str(submission.get("third_party_involved", "")).strip().upper() == "Y"
    description = str(submission.get("description", "")).lower()
    own_damage = (not third_party) or any(p in description for p in own_damage_terms)
    if policy["cover_type"] == "ThirdPartyOnly" and own_damage:
        fail("COVER_EXCLUDES_LOSS", "policy is Third Party Only and the loss claimed is own damage")
    if policy["cover_type"] == "ThirdPartyFireTheft" and own_damage:
        fire_or_theft = any(p in description for p in ("fire", "stolen", "theft"))
        if not fire_or_theft:
            fail("COVER_EXCLUDES_LOSS", "policy is Third Party, Fire & Theft and the loss is neither fire nor theft")

    # Rule 8 check if a claim for this policy and incident date already exists
    if incident:
        dup = conn.execute("SELECT claim_ref FROM claims WHERE policy_no = ? AND incident_date = ?",(policy_no, incident.isoformat()),).fetchone()
        if dup:
            fail("DUPLICATE", f"a claim for this policy and incident date already exists ({dup['claim_ref']})")

    # Rule 9 check if the repair estimate is a numeric value if it is supplied
    if str(submission.get("estimate_eur", "")).strip():
        if to_float(submission.get("estimate_eur")) is None:
            fail("MISSING_MANDATORY", f"repair estimate '{submission.get('estimate_eur')}' is not numeric")

    return result
