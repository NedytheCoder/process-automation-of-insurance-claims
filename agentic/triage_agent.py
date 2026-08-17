# Here's Solution B, the triage agent. This part of the solution is actually making a decision on what happens to it, whether to fast track it, hand it to a claims handler, bump it up to a senior adjuster, or send it straight to the fraud team. I wrote the tool-calling function myself against the OpenAI Chat Completions API instead of using a framework so I can log literally everything the model does, every tool it calls and what comes back which is what I'm using as evidence in the report and the video. It can be used by typing "uv run agentic/triage_agent.py" for triaging every untriaged claim, "uv run agentic/triage_agent.py --limit 5" for just the first 5, "uv run agentic/triage_agent.py --claim (Claim ref)" for just that claim, and "uv run agentic/triage_agent.py --baseline" to run the plain rules-based version for comparison

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv


sys.path.insert(0, str(Path(__file__).resolve().parent))

import tools as T

root = Path(__file__).resolve().parents[1]
outputs = root / "outputs"
db_path = root / "data" / "claims.db"
load_dotenv(root / ".env")

model = os.environ.get("OPENAI_MODEL", "o4-mini")
reasoning_effort = os.environ.get("OPENAI_REASONING_EFFORT", "medium")
max_tool_iterations = 12

system_prompt = """
You are a claims triage analyst at Shannon Mutual Insurance, an Irish motor
insurer. For each claim you are given, decide how it should be handled and
record that decision.
The four triage bands and their routing queues:
  FAST_TRACK -> auto_settlement
    Low value (at or under the fast-track ceiling), liability is clear, no injury, no meaningful fraud indicators. These settle without a handler.
  STANDARD -> claims_handler
    An ordinary claim that needs a person but raises nothing unusual.
  COMPLEX -> senior_adjuster
    High value, personal injury, multiple parties, or disputed liability. Anything likely to become a litigated or contested claim.
  SIU_REFERRAL -> special_investigations
    The pattern of indicators suggests the claim may not be genuine. Refer on suspicion; do not accuse. An SIU referral is an instruction to investigate, not a decision to decline.

How to work:
- Gather evidence before deciding. You have tools for the policy record, the claimant's claim history, a counter-fraud checklist and a financial exposure assessment. Use the ones that are relevant; you do not have to call them all.
- The fraud score is an input, not an answer. A high score on a claim that is otherwise coherent may just reflect an unlucky combination of circumstances - a genuine theft reported late is still a genuine theft. Conversely a modest score with an incoherent narrative may still warrant referral. Say which way you have gone and why.
- Injury outranks value. A modest-value claim with a personal injury element is COMPLEX, because injury claims carry reserve and litigation risk that the repair estimate does not capture.
- When two bands are genuinely arguable, choose the more cautious one and say so in your rationale.

Finish by calling record_triage_decision exactly once. Your rationale is read by a human adjuster who has not seen your reasoning, so it must stand alone: state the band, the one or two facts that drove it, and any point the adjuster should check. Write it in plain English, not bullet points."""

# Selecting the claims
def load_claims(limit, claim_ref, redo):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    if claim_ref:
        sql, params = "SELECT * FROM claims WHERE claim_ref = ?", (claim_ref,)
    elif redo:
        sql, params = "SELECT * FROM claims ORDER BY claim_ref", ()
    else:
        sql, params = ("SELECT * FROM claims WHERE triage_band IS NULL ORDER BY claim_ref"), ()
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()
    return rows[:limit] if limit else rows

def claim_brief(claim):
    return f"""Triage the following claim.
Claim reference : {claim['claim_ref']}
Policy number   : {claim['policy_no']}
Date of incident: {claim['incident_date']}
Date reported   : {claim['reported_date']}
Repair estimate : EUR {claim['estimate_eur']}
Policy excess   : EUR {claim['excess_eur']}
Incident as described by the claimant:
{claim['description']}
"""
#The loop for the agent to work with
def completion(client, messages):
    common = dict(model=model, messages=messages, tools=T.openai_tool_schemas(), tool_choice="auto")
    try:
        return client.chat.completions.create(reasoning_effort=reasoning_effort, **common)
    except Exception as exc:
        if "reasoning_effort" in str(exc) or "unexpected" in str(exc).lower():
            return client.chat.completions.create(temperature=0.2, **common)
        raise

def triage_one(client, claim, verbose = True):
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": claim_brief(claim)},
    ]
    transcript = []
    tool_calls = 0
    started = time.time()
    usage = {"input_tokens": 0, "output_tokens": 0}

    for _ in range(max_tool_iterations):
        response = completion(client, messages)
        if response.usage:
            usage["input_tokens"] += response.usage.prompt_tokens
            usage["output_tokens"] += response.usage.completion_tokens

        choice = response.choices[0]
        msg = choice.message
        
        # For the sake of context, I'm preserving the assistants turn
        messages.append(msg.model_dump(exclude_none=True))

        if choice.finish_reason != "tool_calls" or not msg.tool_calls:
            if msg.content:
                transcript.append({"step": "final_message", "text": msg.content})
            break

        for call in msg.tool_calls:
            tool_calls += 1
            name = call.function.name
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {}
            result = T.dispatch(name, arguments)
            if verbose:
                print(f" -> {name}({json.dumps(arguments)[:70]})")
            transcript.append({"step": "tool_call", "tool": name, "input": arguments, "result": result})
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(result, default=str),
            })
    else:
        transcript.append({"step": "aborted", "reason": f"exceeded {max_tool_iterations} iterations"})

    final = T.get_claim(claim["claim_ref"])
    return {
        "claim_ref": claim["claim_ref"],
        "triage_band": final.get("triage_band"),
        "routed_to": final.get("routed_to"),
        "fraud_score": final.get("fraud_score"),
        "rationale": final.get("agent_rationale"),
        "tool_calls": tool_calls,
        "seconds": round(time.time() - started, 2),
        "usage": usage,
        "transcript": transcript,
    }

# The baseline that I'll use to compare the agent's output with
def baseline_one(claim):
    fraud = T.check_fraud_indicators(claim["claim_ref"])
    exposure = T.assess_financial_exposure(claim["claim_ref"])
    desc = (claim["description"] or "").lower()
    injury = any(w in desc for w in ("injur", "pain", "hospital", "whiplash", "ambulance", "fractur"))
    score = fraud.get("fraud_score", 0)
    if score >= 50:
        band, queue = "SIU_REFERRAL", "special_investigations"
    elif injury or exposure["exposure_band"] == "high":
        band, queue = "COMPLEX", "senior_adjuster"
    elif exposure["exposure_band"] == "low":
        band, queue = "FAST_TRACK", "auto_settlement"
    else:
        band, queue = "STANDARD", "claims_handler"
    return {"claim_ref": claim["claim_ref"], "triage_band": band, "routed_to": queue, "fraud_score": score}

def build_client():
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is not set")
    import openai
    return openai.OpenAI()

def main() -> None:
    ap = argparse.ArgumentParser(description="Shannon Mutual claims triage agent")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--claim", type=str, default=None, help="triage a single claim reference")
    ap.add_argument("--redo", action="store_true", help="re-triage claims that already have a decision")
    ap.add_argument("--baseline", action="store_true", help="run the deterministic baseline instead of the agent")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    claims = load_claims(args.limit, args.claim, args.redo)
    if not claims:
        raise SystemExit(
            "No claims awaiting triage. Run the RPA bot first using uv run rpa_bot/fnol_bot.py --transport http or pass --redo to re-triage claims that already have a decision")

    outputs.mkdir(parents=True, exist_ok=True)

    if args.baseline:
        results = [baseline_one(c) for c in claims]
        path = outputs / "triage_baseline.json"
        path.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"Deterministic baseline written to {path.name} ({len(results)} claims). This is NOT agent output.")
        for r in results:
            print(f"  {r['claim_ref']}  {r['triage_band']:<13} fraud={r['fraud_score']}")
        return

    client = build_client()
    print(f"Triage agent: {model}, {len(claims)} claim(s)\n")

    results = []
    started = time.time()
    for i, claim in enumerate(claims, 1):
        print(f"[{i}/{len(claims)}] {claim['claim_ref']} (EUR {claim['estimate_eur']:,.0f})")
        try:
            r = triage_one(client, claim, verbose=not args.quiet)
        except Exception as exc:
            print(f"{type(exc).__name__}: {exc}")
            results.append({"claim_ref": claim["claim_ref"], "error": f"{type(exc).__name__}: {exc}"})
            continue
        results.append(r)
        if r["triage_band"]:
            print(f"=> {r['triage_band']} -> {r['routed_to']} (fraud {r['fraud_score']}, {r['tool_calls']} tool calls, {r['seconds']}s)")
        else:
            print(" => no decision recorded")
        print()

    elapsed = time.time() - started
    decided = [r for r in results if r.get("triage_band")]
    bands = {}
    for r in decided:
        bands[r["triage_band"]] = bands.get(r["triage_band"], 0) + 1

    summary = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "model": model,
        "claims_triaged": len(decided),
        "claims_attempted": len(results),
        "band_distribution": bands,
        "total_tool_calls": sum(r.get("tool_calls", 0) for r in results),
        "total_seconds": round(elapsed, 2),
        "avg_seconds_per_claim": round(elapsed / max(1, len(results)), 2),
        "total_input_tokens": sum(r.get("usage", {}).get("input_tokens", 0) for r in results),
        "total_output_tokens": sum(r.get("usage", {}).get("output_tokens", 0) for r in results),
    }

    (outputs / "triage_agent_run.json").write_text(json.dumps({"summary": summary, "results": results}, indent=2, default=str), encoding="utf-8")

    print("-" * 58)
    print(f"Triaged: {summary['claims_triaged']}/{summary['claims_attempted']}")
    for band, n in sorted(bands.items()):
        print(f"    {band:<14} {n}")
    print(f"Tool calls: {summary['total_tool_calls']}")
    print(f"Elapsed: {summary['total_seconds']}s ({summary['avg_seconds_per_claim']}s per claim)")
    print(f"Tokens in/out: {summary['total_input_tokens']:,} / {summary['total_output_tokens']:,}")
    print("-" * 58)
    print("Transcript: outputs/triage_agent_run.json")

if __name__ == "__main__":
    main()
