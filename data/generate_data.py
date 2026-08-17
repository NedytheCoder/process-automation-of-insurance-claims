import csv
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font

here = Path(__file__).resolve().parent
db_path = here / "claims.db"
inbox = here / "fnol_inbox"
batch_csv = here / "fnol_batch.csv"

seed = 20260731
random.seed(seed)

today = date(2026, 7, 20)

cover_types = ["Comprehensive", "ThirdPartyFireTheft", "ThirdPartyOnly"]

first_names = ["Aoife", "Cian", "Niamh", "Darragh", "Sinead", "Eoin", "Roisin", "Padraig", "Orla", "Fergal", "Maeve", "Ruairi", "Clodagh", "Donal", "Sorcha", "Tadhg", "Blathnaid", "Oisin", "Grainne", "Cormac", "Ailbhe", "Diarmuid", "Neasa", "Lorcan", "Fiadh", "Barra", "Eimear", "Ronan", "Saoirse", "Colm"]

last_names = [
    "Byrne", "Murphy", "Kelly", "O'Sullivan", "Walsh", "Smith", "O'Brien",
    "Ryan", "O'Connor", "Doyle", "McCarthy", "Gallagher", "Doherty", "Kennedy",
    "Lynch", "Murray", "Quinn", "Moore", "McLoughlin", "O'Carroll",
]

vehicles = [("Toyota", "Corolla"), ("Volkswagen", "Golf"), ("Hyundai", "Tucson"), ("Ford", "Focus"), ("Nissan", "Qashqai"), ("Skoda", "Octavia"), ("Kia", "Sportage"), ("Peugeot", "308"), ("Renault", "Clio"), ("BMW", "3 Series"), ("Audi", "A4"), ("Opel", "Astra")]

county_codes = ["D", "C", "G", "L", "LK", "KE", "MH", "WH", "WX", "T"]

locations = ["N7 southbound, Junction 9 Naas", "Patrick Street, Cork", "Car park, Dundrum Town Centre, Dublin 16", "R445 near Portlaoise", "Salthill Road Lower, Galway", "M50 northbound between J13 and J12", "Main Street, Ennis, Co. Clare", "Quinsborough Road, Bray, Co. Wicklow", "Tesco car park, Athlone", "Shop Street junction, Drogheda", "N25 approaching Waterford city", "Residential estate, Blanchardstown, Dublin 15"]

def reg(year):
    half = random.choice([1, 2])
    return f"{str(year)[2:]}{half}-{random.choice(county_codes)}-{random.randint(1000, 99999)}"

def name():
    return f"{random.choice(first_names)} {random.choice(last_names)}"

def email(name):
    first, last = name.lower().replace("'", "").split(" ", 1)
    return f"{first}.{last.replace(' ', '')}@example.ie"

def build_policies(n = 40):
    policies = []
    for i in range(n):
        holder = name()
        make, model = random.choice(vehicles)
        veh_year = random.randint(2014, 2025)
        # I made policies to be mostly active, with a few no longer active or cancelled, so the FNOL set can exercise the "policy not active" rule
        roll = random.random()
        if roll < 0.80:
            status = "Active"
            start = today - timedelta(days=random.randint(20, 340))
        elif roll < 0.92:
            status = "Lapsed"
            start = today - timedelta(days=random.randint(400, 700))
        else:
            status = "Cancelled"
            start = today - timedelta(days=random.randint(200, 500))
        end = start + timedelta(days=365)
        cover = random.choices(cover_types, weights=[0.68, 0.20, 0.12])[0]
        excess = random.choice([250, 300, 500, 750, 1000])
        policies.append(
            {
                "policy_no": f"SM-{100000 + i * 7 + random.randint(0, 6)}",
                "holder_name": holder,
                "holder_email": email(holder),
                "vehicle_reg": reg(veh_year),
                "vehicle_make": make,
                "vehicle_model": model,
                "vehicle_year": veh_year,
                "cover_type": cover,
                "excess_eur": excess,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "status": status,
                "ncb_years": random.randint(0, 12),
                "annual_premium_eur": round(random.uniform(420, 1850), 2),
            }
        )
    return policies

def build_history(policies):
    history = []
    ref = 5000
    for p in policies:
        # I made most policies free of claim, and left a few as regular claimants
        n_prior = random.choices([0, 1, 2, 3], weights=[65, 25, 7, 3])[0]
        for _ in range(n_prior):
            ref += 1
            incident = today - timedelta(days=random.randint(60, 1400))
            history.append(
                {
                    "claim_ref": f"CLM-{ref}",
                    "policy_no": p["policy_no"],
                    "incident_date": incident.isoformat(),
                    "claim_type": random.choice(
                        ["Collision", "Theft", "Windscreen", "Fire", "Vandalism", "Storm"]
                    ),
                    "settled_amount_eur": round(random.uniform(300, 14000), 2),
                    "outcome": random.choices(
                        ["Settled", "Withdrawn", "Repudiated"],
                        weights=[90, 7, 3],
                    )[0],
                }
            )
    return history

# I'll be defining story plots that range in severity and complexity. Everyone of them is a tuple like this (description, estimated cost).
clean_minor = [
    ("Reversing out of a parking space at low speed and clipped a bollard. "
     "Damage is limited to the rear bumper - a scuff and a small crack. "
     "Car is fully driveable, nobody else involved, no injuries.", 640),
    ("Stone thrown up by a lorry on the motorway cracked the windscreen on the "
     "passenger side. No other damage. Still driving the car but the crack is "
     "spreading.", 380),
    ("Someone opened their door into my driver's side door in the car park and "
     "left a note. Dent and paint damage on one panel only. No injuries.", 720),
    ("Wing mirror clipped by a passing van on a narrow road. Mirror housing "
     "shattered, glass intact. No other contact, no injuries to anyone.", 295),
    ("Trolley rolled into the side of the car in a supermarket car park. Two "
     "shallow dents on the rear passenger door. Car drives fine.", 510),
    ("Kerbed the alloy badly avoiding a pothole. Tyre held but the rim is "
     "buckled. No collision with another vehicle and no injuries.", 430),
]

clean_standard = [
    ("Rear-ended at a roundabout while stationary. Boot will not close, rear "
     "quarter panel pushed in and the bumper is hanging. Third party admitted "
     "fault at the scene and we exchanged details. I have some neck stiffness "
     "but did not go to hospital.", 4200),
    ("Lost control on a wet bend and went into the ditch. Front nearside is "
     "badly damaged, airbag deployed, car had to be recovered on a truck. No "
     "other vehicle involved. I was checked over by a GP the next day.", 8900),
    ("Side impact at a junction - other driver came through a stop sign. Both "
     "doors on the passenger side are caved in and the car is undriveable. "
     "Gardai attended and took details from both of us.", 7350),
    ("Car was broken into overnight outside the house. Window smashed, steering "
     "column damaged where they tried to start it, and the stereo is gone. "
     "Reported to the Gardai the same morning.", 2850),
    ("Hit a deer on a rural road after dark. Front end, bonnet and radiator all "
     "damaged, car is not driveable. No other vehicle and no injuries but the "
     "animal was killed.", 5600),
    ("Storm brought a large branch down onto the roof of the car while it was "
     "parked at home. Roof is dented, windscreen cracked and one rear window "
     "is broken. Nobody was in the vehicle.", 3900),
]

complex_injury = [
    ("Multi-vehicle collision on the M50 in slow-moving traffic. Four cars "
     "involved. My passenger was taken to hospital by ambulance with a "
     "suspected fractured wrist and I have significant back pain. The car is "
     "almost certainly a write-off. Gardai and fire brigade attended.", 21500),
    ("A motorcyclist went into the side of my car at a junction. He was taken "
     "away by ambulance with leg injuries. I am shaken but physically ok. "
     "Gardai attended and there is a Garda report reference. Liability is "
     "disputed - he says I pulled out, I say he was speeding.", 18700),
    ("Collision with a taxi carrying three passengers. All three passengers "
     "are claiming for whiplash and the taxi driver is claiming loss of "
     "earnings. My own car has heavy front-end damage. This is going to be a "
     "contested liability case.", 26400),
]

fraud_flagged = [
    ("Car was stolen from outside a friend's house sometime during the night. "
     "It has not been recovered. I do not have the spare key to hand and I "
     "cannot remember exactly where I parked it. Reporting it now, about nine "
     "days after it happened.", 16800),
    ("Vehicle was completely destroyed by fire in a laneway. I had left it "
     "there because it was making a noise. No witnesses. I am claiming the "
     "full market value.", 13200),
    ("Collided with a vehicle at a quiet crossroads. There were four people in "
     "my car and all of them now have neck and back pain. The damage to the "
     "cars is quite light but everyone wants to claim. No Gardai were called "
     "and we did not take photographs.", 19500),
]

def build_fnol(policies):
    active = [p for p in policies if p["status"] == "Active"]
    lapsed = [p for p in policies if p["status"] == "Lapsed"]
    cancelled = [p for p in policies if p["status"] == "Cancelled"]
    tpo = [p for p in active if p["cover_type"] == "ThirdPartyOnly"]
    comprehensive = [p for p in active if p["cover_type"] == "Comprehensive"]
    if not tpo:
        downgraded = comprehensive.pop()
        downgraded["cover_type"] = "ThirdPartyOnly"
        tpo = [downgraded]

    rows = []
    sub = 9000

    # This will be our helper function to add FNOL submissions to the list because I want to be able to add some defected submissions that are missing fields or have other problems, and I don't want to have to repeat the code for generating the common fields.
    def add(policy, narrative, *, defect="", override=None):
        nonlocal sub
        sub += 1
        desc, estimate = narrative
        incident = today - timedelta(days=random.randint(1, 25))
        received = incident + timedelta(days=random.randint(0, 3))
        row = {
            "submission_id": f"FNOL-{sub}",
            "received_at": received.isoformat(),
            "policy_no": policy["policy_no"] if policy else "SM-999999",
            "claimant_name": policy["holder_name"] if policy else "Unknown Claimant",
            "claimant_email": policy["holder_email"] if policy else "unknown@example.ie",
            "vehicle_reg": policy["vehicle_reg"] if policy else "241-D-11111",
            "incident_date": incident.isoformat(),
            "incident_time": f"{random.randint(6, 22):02d}:{random.choice(['00','15','30','45'])}",
            "location": random.choice(locations),
            "description": desc,
            "third_party_involved": "Y" if "third party" in desc.lower() or "other driver" in desc.lower() or "taxi" in desc.lower() else "N",
            "injuries_reported": "Y" if any(word in desc.lower() for word in ["injur", "pain", "hospital", "whiplash", "ambulance"]) else "N",
            "garda_reported": "Y" if "gardai" in desc.lower() or "garda" in desc.lower() else "N",
            "estimate_eur": estimate,
            "photos_attached": random.choice(["Y", "Y", "Y", "N"]),
            "expected_defect": defect,  # For this part, the RPA bot should not see it for the sake of testing the validation rules.
        }
        if override:
            row.update(override)
        rows.append(row)
        return row

    # Here's the part that creates the FNOL submissions. I made 3 categories namely clean, fraud-flagged, and defected. The clean ones should be accepted by the RPA bot no problem, the fraud-flagged ones should be accepted but flagged for further review, and the defected ones should be rejected by the RPA bot.
    for narrative in clean_minor:
        add(random.choice(comprehensive), narrative)
    for narrative in clean_standard:
        add(random.choice(comprehensive), narrative)
    for narrative in complex_injury[:2]:
        add(random.choice(comprehensive), narrative)

    # Here are 3 submissions that are likely to be flagged for fraud, because they are reported very late and/or have other suspicious characteristics. The RPA bot should accept them but flag them for further review.
    for narrative in fraud_flagged:
        p = random.choice(comprehensive)
        late = today - timedelta(days=random.randint(9, 16))
        add(p, narrative, override={
            "incident_date": late.isoformat(),
            "received_at": today.isoformat(),   # The info was received today but incident date is 9 to 16 days ago which is quite suspicious
            "garda_reported": "N",
            "photos_attached": "N",
        })

    # Here are some submissions that should be rejected by the RPA bot because they violate the validation rules. I made sure to include a variety of defects, so the RPA bot can be tested against all of them.
    add(None, clean_standard[0], defect="POLICY_NOT_FOUND")
    if lapsed:
        add(random.choice(lapsed), clean_minor[0], defect="POLICY_NOT_ACTIVE")
    if cancelled:
        add(random.choice(cancelled), clean_minor[1], defect="POLICY_NOT_ACTIVE")
    add(random.choice(comprehensive), clean_minor[2], defect="REG_MISMATCH", override={"vehicle_reg": reg(2022)})
    add(random.choice(comprehensive), clean_standard[1], defect="MISSING_ESTIMATE", override={"estimate_eur": ""})
    future = today + timedelta(days=4)
    add(random.choice(comprehensive), clean_minor[3], defect="INCIDENT_DATE_INVALID", override={"incident_date": future.isoformat(), "received_at": today.isoformat()})

    # A few submissions that should be rejected because the policy does not cover the type of claim being made. For example, a ThirdPartyOnly policy should not be able to claim for damage to their own car.
    add(random.choice(tpo), clean_standard[4], defect="COVER_EXCLUDES_LOSS")

    # A case of duplication, just to see if the rpa finds it
    original = rows[3]
    add(None, clean_minor[3], defect="DUPLICATE", override={
        "policy_no": original["policy_no"],
        "claimant_name": original["claimant_name"],
        "claimant_email": original["claimant_email"],
        "vehicle_reg": original["vehicle_reg"],
        "incident_date": original["incident_date"],
        "received_at": original["received_at"],
        "description": original["description"],
        "estimate_eur": original["estimate_eur"],
    })

    random.shuffle(rows)
    return rows

# I'll be initiallizing a simple sqlite database to serve as the company's policy and claim history. The RPA bot will be able to query this database to validate the incoming FNOL submissions
schema = """
DROP TABLE IF EXISTS policies;
DROP TABLE IF EXISTS claim_history;
DROP TABLE IF EXISTS claims;

CREATE TABLE policies (
    policy_no          TEXT PRIMARY KEY,
    holder_name        TEXT NOT NULL,
    holder_email       TEXT NOT NULL,
    vehicle_reg        TEXT NOT NULL,
    vehicle_make       TEXT NOT NULL,
    vehicle_model      TEXT NOT NULL,
    vehicle_year       INTEGER NOT NULL,
    cover_type         TEXT NOT NULL,
    excess_eur         INTEGER NOT NULL,
    start_date         TEXT NOT NULL,
    end_date           TEXT NOT NULL,
    status             TEXT NOT NULL,
    ncb_years          INTEGER NOT NULL,
    annual_premium_eur REAL NOT NULL
);

CREATE TABLE claim_history (
    claim_ref          TEXT PRIMARY KEY,
    policy_no          TEXT NOT NULL REFERENCES policies(policy_no),
    incident_date      TEXT NOT NULL,
    claim_type         TEXT NOT NULL,
    settled_amount_eur REAL NOT NULL,
    outcome            TEXT NOT NULL
);

-- This is the table that the RPA bot will be inserting new claims into and also the table to which it knows whether someone has claimed before.
CREATE TABLE claims (
    claim_ref        TEXT PRIMARY KEY,
    submission_id    TEXT NOT NULL,
    policy_no        TEXT NOT NULL,
    incident_date    TEXT NOT NULL,
    reported_date    TEXT NOT NULL,
    description      TEXT NOT NULL,
    estimate_eur     REAL,
    excess_eur       INTEGER,
    validation_state TEXT NOT NULL,
    triage_band      TEXT,
    fraud_score      INTEGER,
    routed_to        TEXT,
    agent_rationale  TEXT,
    created_at       TEXT NOT NULL
);

CREATE INDEX idx_history_policy ON claim_history(policy_no);
CREATE INDEX idx_claims_policy  ON claims(policy_no);
"""
export_columns = [
    "submission_id", "received_at", "policy_no", "claimant_name",
    "claimant_email", "vehicle_reg", "incident_date", "incident_time",
    "location", "description", "third_party_involved", "injuries_reported",
    "garda_reported", "estimate_eur", "photos_attached",
]

def write_db(policies, history):
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.executescript(schema)
    conn.executemany(
        "INSERT INTO policies VALUES (:policy_no,:holder_name,:holder_email,"
        ":vehicle_reg,:vehicle_make,:vehicle_model,:vehicle_year,:cover_type,"
        ":excess_eur,:start_date,:end_date,:status,:ncb_years,:annual_premium_eur)",
        policies,
    )
    conn.executemany(
        "INSERT INTO claim_history VALUES (:claim_ref,:policy_no,:incident_date,"
        ":claim_type,:settled_amount_eur,:outcome)",
        history,
    )
    conn.commit()
    conn.close()

def write_fnol_files(rows):
    if inbox.exists():
        for f in inbox.glob("*.xlsx"):
            f.unlink()
    inbox.mkdir(parents=True, exist_ok=True)

    for row in rows:
        wb = Workbook()
        ws = wb.active
        ws.title = "FNOL"
        ws["A1"] = "Shannon Mutual Insurance - First Notification of Loss"
        ws["A1"].font = Font(bold=True, size=13)
        ws["A2"] = "Received via broker portal. Fields as submitted by claimant."
        r = 4
        for col in export_columns:
            ws.cell(row=r, column=1, value=col)
            ws.cell(row=r, column=2, value=row[col])
            r += 1
        ws.column_dimensions["A"].width = 24
        ws.column_dimensions["B"].width = 96
        wb.save(inbox / f"{row['submission_id']}.xlsx")

    with batch_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=export_columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in export_columns})

def main():
    policies = build_policies()
    history = build_history(policies)
    fnol = build_fnol(policies)
    write_db(policies, history)
    write_fnol_files(fnol)
    defects = [r["expected_defect"] for r in fnol if r["expected_defect"]]
    print(f"Writing to {db_path.name}: {len(policies)} policies, {len(history)} historical claims")
    print(f"Finished writing {len(fnol)} FNOL submissions to {inbox.name}/ and {batch_csv.name}")
    print(f"There're {len(fnol) - len(defects)} clean submissions and {len(defects)} submissions with defects that should be rejected by the RPA bot.")
    for s in sorted(set(defects)):
        print(f"{s:<24} x{defects.count(s)}")

if __name__ == "__main__":
    main()
