# Here's solution A, the RPA bot. It handles FNOL intake, checks eligibility, and gets it registered as a claim. It can be used by typing "uv run rpa_bot/fnol_bot.py" for headless Chrome, "uv run rpa_bot/fnol_bot.py --show" for visible browser (for the demo), "uv run rpa_bot/fnol_bot.py --transport http" for browserless operation, and "uv run rpa_bot/fnol_bot.py --limit 5" to process only the first 5 submissions.
import argparse
import csv
import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from openpyxl import load_workbook
sys.path.insert(0, str(Path(__file__).resolve().parent))
from validation import validate, ValidationResult

root = Path(__file__).resolve().parents[1]
db_path = root / "data" / "claims.db"
inbox = root / "data" / "fnol_inbox"
outputs = root / "outputs"
emails = outputs / "query_letters"
portal_url = "http://127.0.0.1:5055"

portal_user = "sm_bot"
portal_pass = "Claims2026!"

query_letter_text = {
    "POLICY_NOT_FOUND": "we cannot trace a policy under the number you quoted",
    "POLICY_NOT_ACTIVE": "our records show the policy was not active on the date of the incident",
    "POLICY_NOT_IN_FORCE": "the date of the incident falls outside your period of cover",
    "REG_MISMATCH": "the vehicle registration you gave does not match the vehicle insured under this policy",
    "INCIDENT_DATE_INVALID": "there is a problem with the incident date you supplied",
    "MISSING_MANDATORY": "some required information was missing from your submission",
    "COVER_EXCLUDES_LOSS": "the type of loss you describe is not covered by your current level of cover",
    "DUPLICATE": "we have already opened a claim for this incident",
}

# First we start with reading the submissions
def read_submission(path):
    wb = load_workbook(path, data_only=True)
    ws = wb.active
    fields = {}
    for row in ws.iter_rows(min_row=4, max_col=2, values_only=True):
        key, value = row[0], row[1]
        if key:
            fields[str(key).strip()] = "" if value is None else value
    wb.close()
    return fields

# Then we define the transport layer to the portal which can be either Selenium or HTTP
class PortalTransport:
    def sign_in(self): ...
    def register_claim(self, payload): ...
    def close(self): ...

class SeleniumTransport(PortalTransport):
    def __init__(self, headless = True, slow = 0.0):
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options

        opts = Options()
        if headless:
            opts.add_argument("--headless=new")
        opts.add_argument("--window-size=1280,1000")
        opts.add_argument("--log-level=3")
        opts.add_experimental_option("excludeSwitches", ["enable-logging"])
        self.driver = webdriver.Chrome(options=opts)
        self.driver.implicitly_wait(5)
        self.slow = slow

    def pause(self):
        if self.slow:
            time.sleep(self.slow)

    def sign_in(self):
        from selenium.webdriver.common.by import By

        d = self.driver
        d.get(portal_url + "/")
        d.find_element(By.ID, "username").send_keys(portal_user)
        d.find_element(By.ID, "password").send_keys(portal_pass)
        self.pause()
        d.find_element(By.ID, "btn-signin").click()
        if "/claims/new" not in d.current_url:
            raise RuntimeError("ClaimsPortal sign-in failed. Kindly check the credentials")

    def register_claim(self, payload):
        from selenium.webdriver.common.by import By

        d = self.driver
        d.get(portal_url + "/claims/new")
        for field, value in payload.items():
            if field == "validation_state":
                continue
            el = d.find_element(By.ID, field)
            el.clear()
            el.send_keys(str(value))
        from selenium.webdriver.support.ui import Select
        Select(d.find_element(By.ID, "validation_state")).select_by_value(
            payload.get("validation_state", "VALID"))
        self.pause()
        d.find_element(By.ID, "btn-submit").click()
        return d.find_element(By.ID, "claim-ref").text.strip()

    def close(self):
        try:
            self.driver.quit()
        except Exception:
            pass

class HttpTransport(PortalTransport):
    def __init__(self):
        import requests
        self.session = requests.Session()

    def sign_in(self):
        r = self.session.post(
            portal_url + "/",
            data={"username": portal_user, "password": portal_pass},
            allow_redirects=True, timeout=10,
        )
        if "Register new claim" not in r.text:
            raise RuntimeError("ClaimsPortal sign-in failed. Kindly check the credentials")

    def register_claim(self, payload):
        import re
        r = self.session.post(portal_url + "/claims/new", data=payload, timeout=10)
        m = re.search(r'id="claim-ref">([^<]+)<', r.text)
        if not m:
            raise RuntimeError("claim reference not found on confirmation page")
        return m.group(1).strip()

    def close(self):
        self.session.close()


def wait_for_portal(timeout = 20):
    import requests
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if requests.get(portal_url + "/healthz", timeout=2).status_code == 200:
                return
        except Exception:
            time.sleep(0.5)
    raise SystemExit( f"ClaimsPortal is not responding at {portal_url}.\n Start it first:  python rpa_bot/portal/app.py")

# Now this step is for handling issues with the submissions. Imitating an email format in python isn't as easy as I thought, but I think this is a good enough solution for now
def write_query_letter(submission, result):
    emails.mkdir(parents=True, exist_ok=True)
    reasons = [query_letter_text.get(f.code, f.message) for f in result.failures]
    body = f"""
    To:      {submission.get('claimant_email', 'unknown')}
    From:    claims@shannonmutual.ie
    Subject: Your claim notification {result.submission_id} - further information needed
    Dear {submission.get('claimant_name', 'Claimant')},
    Thank you for notifying us of the incident on {submission.get('incident_date', '')}.
    Before we can open a claim we need to resolve the following:"""
    for i, reason in enumerate(reasons, 1):
        body += f" {i}. Unfortunately {reason}.\n"
        body += f"""
        Please reply to this email with the corrected details, quoting reference
        {result.submission_id}. If you believe the information you gave was correct,
        call us on 01 555 0100 and we will review the policy record with you.
        Kind regards,
        Claims Department
        Shannon Mutual Insurance
        --
        Generated automatically by the FNOL intake bot on
        {datetime.now().strftime('%d %B %Y at %H:%M')}.
        Rule(s) triggered: {', '.join(result.codes)}"""
    path = emails / f"{result.submission_id}_query.txt"
    path.write_text(body, encoding="utf-8")
    return path

def reset_outputs():
    emails.mkdir(parents=True, exist_ok=True)
    for f in emails.glob("*.txt"):
        f.unlink()
    for name in ("rpa_run_log.json", "rpa_exception_queue.csv"):
        p = outputs / name
        if p.exists():
            p.unlink()
    # Decided to add a reset of the database for every run to prevent tripping the bot from filling duplicates
    if db_path.exists():
        conn = sqlite3.connect(db_path)
        try:
            table_exists = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='claims'"
            ).fetchone()
            if table_exists:
                conn.execute("DELETE FROM claims")
                conn.commit()
        finally:
            conn.close()

def run(transport_name, headless, limit, slow):
    outputs.mkdir(parents=True, exist_ok=True)
    reset_outputs()
    wait_for_portal()
    files = sorted(inbox.glob("FNOL-*.xlsx"))
    if limit:
        files = files[:limit]
    if not files:
        raise SystemExit(f"No FNOL submissions found in {inbox}. Run: uv run data/generate_data.py")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    transport = ( SeleniumTransport(headless=headless, slow=slow) if transport_name == "selenium" else HttpTransport())

    started = time.time()
    log = []
    registered = referred = errored = 0

    try:
        transport.sign_in()
        print(f"Signed in to ClaimsPortal as {portal_user} ({transport_name} transport)\n")
        for path in files:
            t0 = time.time()
            submission = read_submission(path)
            sub_id = submission.get("submission_id", path.stem)
            entry = {"submission_id": sub_id, "file": path.name}
            try:
                result = validate(submission, conn)
                entry["rules_failed"] = result.codes
                if result.passed:
                    payload = {
                        "submission_id": sub_id,
                        "policy_no": str(submission["policy_no"]).strip(),
                        "incident_date": str(submission["incident_date"]).strip(),
                        "reported_date": str(submission["received_at"]).strip(),
                        "estimate_eur": str(submission["estimate_eur"]).strip(),
                        "excess_eur": str(result.excess_eur or ""),
                        "description": str(submission["description"]).strip(),
                        "validation_state": "VALID",
                    }
                    claim_ref = transport.register_claim(payload)
                    entry.update(outcome="REGISTERED", claim_ref=claim_ref)
                    registered += 1
                    print(f"[OK] {sub_id}  ->  {claim_ref}")
                else:
                    letter = write_query_letter(submission, result)
                    entry.update(outcome="REFERRED", claim_ref=None, detail=result.summary, query_letter=letter.name)
                    referred += 1
                    print(f"[REF] {sub_id}  ->  {', '.join(result.codes)}")

            except Exception as exc:  # Watching out for the bot here so that it doesn't crash and burn on a single submission
                entry.update(outcome="ERROR", error=f"{type(exc).__name__}: {exc}")
                errored += 1
                print(f"  [ERR] {sub_id}  ->  {type(exc).__name__}: {exc}")
            entry["seconds"] = round(time.time() - t0, 3)
            log.append(entry)
    finally:
        transport.close()
        conn.commit()
        conn.close()
    elapsed = time.time() - started
    summary = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "transport": transport_name,
        "submissions_processed": len(files),
        "registered_straight_through": registered,
        "referred_to_exception_queue": referred,
        "errors": errored,
        "straight_through_rate_pct": round(100 * registered / len(files), 1),
        "total_seconds": round(elapsed, 2),
        "avg_seconds_per_submission": round(elapsed / len(files), 2),
    }

    (outputs / "rpa_run_log.json").write_text(
        json.dumps({"summary": summary, "items": log}, indent=2), encoding="utf-8")

    with (outputs / "rpa_exception_queue.csv").open(
            "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["submission_id", "rules_failed", "detail", "query_letter"])
        for e in log:
            if e.get("outcome") == "REFERRED":
                w.writerow([e["submission_id"], "|".join(e["rules_failed"]), e.get("detail", ""), e.get("query_letter", "")])

    print(f"\n{'-' * 58}")
    print(f"  Processed          : {summary['submissions_processed']}")
    print(f"  Registered (STP)   : {registered}")
    print(f"  Referred to queue  : {referred}")
    print(f"  Errors             : {errored}")
    print(f"  Straight-through   : {summary['straight_through_rate_pct']}%")
    print(f"  Elapsed            : {summary['total_seconds']}s ({summary['avg_seconds_per_submission']}s per submission)")
    print(f"{'-' * 58}")
    print(f"  Run log            : outputs/rpa_run_log.json")
    print(f"  Exception queue    : outputs/rpa_exception_queue.csv")
    print(f"  Query letters      : outputs/query_letters/")
    return summary

def main():
    ap = argparse.ArgumentParser(description="Shannon Mutual FNOL intake bot")
    ap.add_argument("--transport", choices=["selenium", "http"], default="selenium", help="selenium drives a real browser; http is the browserless fallback")
    ap.add_argument("--show", action="store_true", help="run the browser visibly (for the demonstration video)")
    ap.add_argument("--slow", type=float, default=0.0, help="seconds to pause between UI actions, e.g. 0.6 for the demo")
    ap.add_argument("--limit", type=int, default=None, help="process only the first N submissions")
    args = ap.parse_args()
    try:
        run(args.transport, headless=not args.show, limit=args.limit, slow=args.slow)
    except Exception as exc:
        if args.transport == "selenium":
            print(f"\nSelenium transport failed ({type(exc).__name__}: {exc})")
            print("Retrying with the browserless HTTP transport...\n")
            run("http", headless=True, limit=args.limit, slow=0.0)
        else:
            raise

if __name__ == "__main__":
    main()
