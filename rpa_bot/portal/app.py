# This is just the web front-end for Shannon Mutual's claims portal. On purpose there's no API here. The whole point is to show RPA actually being useful in a spot where you can't just hit an API, you've gotta use the UI like everyone else does. So the bot logs in, fills the form out itself, and reads the confirmation off the screen after, basically doing exactly what a claims handler would do by hand. When you're trying to start the app, you can just run this file and it will serve the portal on http://127.0.0.1:5055

import sqlite3
from datetime import datetime
from pathlib import Path

from flask import (Flask, redirect, render_template, request, session, url_for)

db_path = Path(__file__).resolve().parents[2] / "data" / "claims.db"

# These are the credentials that the RPA bot uses to log in to the portal, but in a real production deployment they would be stored in a secure vault and rotated regularly. The bot will have to retrieve them from the vault at runtime. I wrote about this in the report, and it's a key part of the security considerations for RPA in production environments. For this demo, we're keeping it simple and hardcoding them here
portal_user = "sm_bot"
portal_pass = "Claims2026!"

app = Flask(__name__)
app.secret_key = "iapa-ca-demo-secret"  # nosec - local demo only

def db():
    conn = sqlite3.connect(db_path) 
    conn.row_factory = sqlite3.Row
    return conn

def next_claim_ref(conn):
    row = conn.execute("SELECT COUNT(*) AS n FROM claims").fetchone()
    return f"CLM-{7000 + row['n'] + 1}"

def login_required(view):
    def wrapper(*args, **kwargs):
        if not session.get("user"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    wrapper.__name__ = view.__name__
    return wrapper

@app.route("/", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if (request.form.get("username") == portal_user and request.form.get("password") == portal_pass):
            session["user"] = portal_user
            return redirect(url_for("new_claim"))
        error = "Invalid username or password."
    return render_template("login.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/claims/new", methods=["GET", "POST"])
@login_required
def new_claim():
    if request.method == "GET":
        return render_template("new_claim.html")
    f = request.form
    conn = db()
    ref = next_claim_ref(conn)
    conn.execute("""INSERT INTO claims (claim_ref, submission_id, policy_no, incident_date, reported_date, description, estimate_eur, excess_eur, validation_state, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            ref,
            f.get("submission_id", ""),
            f.get("policy_no", ""),
            f.get("incident_date", ""),
            f.get("reported_date", ""),
            f.get("description", ""),
            float(f["estimate_eur"]) if f.get("estimate_eur") else None,
            int(f["excess_eur"]) if f.get("excess_eur") else None,
            f.get("validation_state", "VALID"),
            datetime.now().isoformat(timespec="seconds"),
        ),
    )
    conn.commit()
    conn.close()
    return render_template("confirmation.html", claim_ref=ref, submission_id=f.get("submission_id", ""))

@app.route("/claims")
@login_required
def list_claims():
    conn = db()
    rows = conn.execute("SELECT * FROM claims ORDER BY created_at DESC, claim_ref DESC").fetchall()
    conn.close()
    return render_template("claims.html", claims=rows)

@app.route("/healthz")
def healthz():
    return {"status": "ok"}, 200

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5055, debug=False)
