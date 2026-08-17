# The tools that the agent are specified here. They are intentionally narrow and deterministic, so that the model can reason about the claim without the tools making the decision for it. The only tool that writes back to the claims register is record_triage_decision, which is the single, auditable write-back point. Everything else is read-only, so a misbehaving agent cannot corrupt the claims register.
import sqlite3
from datetime import date, datetime
from pathlib import Path

db_path = Path(__file__).resolve().parents[1] / "data" / "claims.db"

# These are the cost thresholds to know the bands of claims, not for the model's judgement.
fast_track_max_cost = 1500
complex_cost_eur = 15000

today = date(2026, 7, 20)

def connect():
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

def d(value):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None

# These are the read-only tools that the agent uses to understand what's going on
def get_claim(claim_ref):
    with connect() as conn:
        row = conn.execute("SELECT * FROM claims WHERE claim_ref = ?", (claim_ref,)).fetchone()
    if row is None:
        return {"error": f"claim {claim_ref} not found"}
    return dict(row)

def get_policy(policy_no):
    with connect() as conn:
        row = conn.execute("SELECT * FROM policies WHERE policy_no = ?", (policy_no,)).fetchone()
    if row is None:
        return {"error": f"policy {policy_no} not found"}
    p = dict(row)
    start = d(p["start_date"])
    p["policy_age_days"] = (today - start).days if start else None
    return p

def get_claim_history(policy_no):
    with connect() as conn:
        rows = conn.execute("SELECT claim_ref, incident_date, claim_type, settled_amount_eur, outcome FROM claim_history WHERE policy_no = ? ORDER BY incident_date DESC", (policy_no,)).fetchall()
    claims = [dict(r) for r in rows]
    repudiated = sum(1 for c in claims if c["outcome"] == "Repudiated")
    withdrawn = sum(1 for c in claims if c["outcome"] == "Withdrawn")
    recent = sum(1 for c in claims if (dt := d(c["incident_date"])) and (today - dt).days <= 730)
    return {
        "policy_no": policy_no,
        "prior_claim_count": len(claims),
        "claims_in_last_24_months": recent,
        "repudiated_count": repudiated,
        "withdrawn_count": withdrawn,
        "total_settled_eur": round(sum(c["settled_amount_eur"] for c in claims), 2),
        "claims": claims,
    }

def check_fraud_indicators(claim_ref):
    claim = get_claim(claim_ref)
    if "error" in claim:
        return claim
    policy = get_policy(claim["policy_no"])
    history = get_claim_history(claim["policy_no"])
    description = (claim.get("description") or "").lower()
    incident = d(claim["incident_date"])
    reported = d(claim["reported_date"])
    lag = (reported - incident).days if incident and reported else 0
    indicators = []

    def flag(name, hit, weight, detail):
        indicators.append({"indicator": name, "triggered": bool(hit), "weight": weight, "detail": detail})
    flag("late_notification", lag >= 7, 20, f"reported {lag} day(s) after the incident")
    flag("no_police_report", "garda" not in description and "police" not in description, 15, "no Garda report referenced in the incident description")
    flag("no_witnesses", "witness" not in description and "no witnesses" in description, 10, "claimant states there were no witnesses")
    flag("recent_policy_inception", (policy.get("policy_age_days") or 999) <= 60, 20, f"policy incepted {policy.get('policy_age_days')} day(s) before today")
    flag("high_prior_frequency", history["claims_in_last_24_months"] >= 2, 15, f"{history['claims_in_last_24_months']} claim(s) in the last 24 months")
    flag("prior_repudiation", history["repudiated_count"] >= 1, 20, f"{history['repudiated_count']} previously repudiated claim(s)")
    flag("total_loss_no_recovery", any(w in description for w in ("stolen", "not been recovered", "destroyed by fire")), 15, "total-loss claim with no vehicle available for inspection")
    flag("multiple_occupant_injury", any(w in description for w in ("all of them", "everyone wants to claim", "all three passengers")), 20, "multiple occupants each presenting injury claims")

    score = min(100, sum(i["weight"] for i in indicators if i["triggered"]))
    return {
        "claim_ref": claim_ref,
        "fraud_score": score,
        "triggered": [i["indicator"] for i in indicators if i["triggered"]],
        "indicators": indicators,
        "guidance": ("score >= 50 normally warrants referral to the Special Investigations Unit; 25-49 warrants adjuster scrutiny"),
    }

def assess_financial_exposure(claim_ref):
    claim = get_claim(claim_ref)
    if "error" in claim:
        return claim
    estimate = claim.get("estimate_eur") or 0.0
    excess = claim.get("excess_eur") or 0
    net = max(0.0, estimate - excess)

    if estimate <= fast_track_max_cost:
        band = "low"
    elif estimate < complex_cost_eur:
        band = "medium"
    else:
        band = "high"

    return {
        "claim_ref": claim_ref,
        "estimate_eur": estimate,
        "policy_excess_eur": excess,
        "net_insurer_exposure_eur": round(net, 2),
        "exposure_band": band,
        "below_excess": estimate <= excess,
        "authority_limits": {
            "fast_track_max_cost": fast_track_max_cost,
            "complex_cost_eur": complex_cost_eur,
        },
    }

# The only part of the code where the agent writes to the db
valid_bands = {"FAST_TRACK", "STANDARD", "COMPLEX", "SIU_REFERRAL"}
valid_queues = {"auto_settlement", "claims_handler", "senior_adjuster", "special_investigations"}

def record_triage_decision(claim_ref, triage_band, routed_to, fraud_score, rationale):
    if triage_band not in valid_bands:
        return {"error": f"triage_band must be one of {sorted(valid_bands)}"}
    if routed_to not in valid_queues:
        return {"error": f"routed_to must be one of {sorted(valid_queues)}"}
    if not 0 <= int(fraud_score) <= 100:
        return {"error": "fraud_score must be between 0 and 100"}
    if len(rationale.strip()) < 40:
        return {"error": "rationale must be at least 40 characters. Explain the decision so a human adjuster can audit it"}

    with connect() as conn:
        cur = conn.execute("UPDATE claims SET triage_band=?, routed_to=?, fraud_score=?, agent_rationale=? WHERE claim_ref=?", (triage_band, routed_to, int(fraud_score), rationale.strip(), claim_ref))
        conn.commit()
        if cur.rowcount == 0:
            return {"error": f"claim {claim_ref} not found"}
    return {"status": "recorded", "claim_ref": claim_ref, "triage_band": triage_band, "routed_to": routed_to}

# The schema that our model sees
tool_schemas = [
    {
        "name": "get_policy",
        "description": (
            "Retrieve the policy record for a policy number: cover type, excess, period of cover, no-claims bonus years and how long the policy has been in force. Call this to understand what the policy actually covers before deciding how to route the claim."),
        "input_schema": {
            "type": "object",
            "properties": {"policy_no": {"type": "string", "description": "e.g. SM-100042"}},
            "required": ["policy_no"],
        },
    },
    {
        "name": "get_claim_history",
        "description": (
            "Retrieve all prior claims on a policy, with counts of recent, withdrawn and repudiated claims. Call this when claim frequency or past conduct is relevant to how much scrutiny this claim needs."),
        "input_schema": {
            "type": "object",
            "properties": {"policy_no": {"type": "string"}},
            "required": ["policy_no"],
        },
    },
    {
        "name": "check_fraud_indicators",
        "description": (
            "Run the insurer's counter-fraud checklist against a claim and return the individual indicators plus a 0-100 score. The score is evidence for your decision, not the decision itself, weigh it against the incident narrative and the policy context."),
        "input_schema": {
            "type": "object",
            "properties": {"claim_ref": {"type": "string", "description": "e.g. CLM-7004"}},
            "required": ["claim_ref"],
        },
    },
    {
        "name": "assess_financial_exposure",
        "description": (
            "Compare the repair estimate against the policy excess and the insurer's delegated authority limits, returning the net exposure and an exposure band. Call this to check whether the claim is within fast-track authority."),
        "input_schema": {
            "type": "object",
            "properties": {"claim_ref": {"type": "string"}},
            "required": ["claim_ref"],
        },
    },
    {
        "name": "record_triage_decision",
        "description": (
            "Record the final triage outcome on the claims register. Call this exactly once, as your last action, after you have gathered enough evidence. The rationale is read by a human adjuster and must justify the band and the routing in plain English."),
        "input_schema": {
            "type": "object",
            "properties": {
                "claim_ref": {"type": "string"},
                "triage_band": {
                    "type": "string",
                    "enum": sorted(valid_bands),
                    "description": (
                        "FAST_TRACK: low value, clear liability, no injury."
                        "STANDARD: ordinary claim needing a handler."
                        "COMPLEX: high value, injury, or disputed liability."
                        "SIU_REFERRAL: fraud indicators require investigation."),
                },
                "routed_to": {"type": "string", "enum": sorted(valid_queues)},
                "fraud_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "rationale": {
                    "type": "string",
                    "description": "At least 40 characters, auditable by a human.",
                },
            },
            "required": ["claim_ref", "triage_band", "routed_to", "fraud_score", "rationale"],
        },
    },
]

def openai_tool_schemas():
    # Here I'm converting the schema into openai's function call format
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["input_schema"],
            },
        }
        for t in tool_schemas
    ]

tool_functions = {
    "get_policy": get_policy,
    "get_claim_history": get_claim_history,
    "check_fraud_indicators": check_fraud_indicators,
    "assess_financial_exposure": assess_financial_exposure,
    "record_triage_decision": record_triage_decision,
}

def dispatch(name, arguments):
    fn = tool_functions.get(name)
    if fn is None:
        return {"error": f"unknown tool '{name}'"}
    try:
        return fn(**arguments)
    except TypeError as exc:
        return {"error": f"bad arguments for {name}: {exc}"}
    except Exception as exc:  # I prefer not letting a tool fault stop the agent from running
        return {"error": f"{type(exc).__name__} in {name}: {exc}"}
