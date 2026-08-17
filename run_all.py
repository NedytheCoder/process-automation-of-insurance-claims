# Here's the one place that runs all the scripts in order to prevent us from having to run multiple scripts in succession. Each step is also runnable on its own, I noted that down in the README.md. The file can be used typing "uv run run_all.py"  to run the full pipeline (the agent will run if key present), "python run_all.py --no-agent" to skip the paid agent step, and "uv run run_all.py --limit 5" for a small sample quick check.
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent
py = sys.executable


def step(title, args, **kw):
    print(f"\n{'=' * 62}\n  {title}\n{'=' * 62}")
    subprocess.run([py, *args], cwd=root, check=True, **kw)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-agent", action="store_true", help="skip the triage agent (no API cost)")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    step("1/4  Generate synthetic data", ["data/generate_data.py"])
    step("2/4  Build BPMN models", ["bpmn/build_bpmn.py"])

    print("\n  Starting mock ClaimsPortal ...")
    portal = subprocess.Popen(
        [py, "rpa_bot/portal/app.py"], cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        bot = ["rpa_bot/fnol_bot.py", "--transport", "http"]
        if args.limit:
            bot += ["--limit", str(args.limit)]
        step("3/4  Run RPA intake bot (Solution A)", bot)

        # Load .env so we can tell whether the agent can run.
        try:
            from dotenv import load_dotenv
            load_dotenv(root / ".env")
        except ImportError:
            pass

        if args.no_agent:
            print("\n  Skipping agent (--no-agent). Running baseline for comparison.")
            step("4/4  Deterministic baseline", ["agentic/triage_agent.py", "--baseline"])
        elif os.environ.get("OPENAI_API_KEY"):
            agent = ["agentic/triage_agent.py"]
            if args.limit:
                agent += ["--limit", str(args.limit)]
            step("4/4  Run triage agent (Solution B)", agent)
        else:
            print("\n  OPENAI_API_KEY not set - running the deterministic baseline instead.\n  Configure .env and re-run to exercise the live agent.")
            step("4/4  Deterministic baseline", ["agentic/triage_agent.py", "--baseline"])
    finally:
        portal.terminate()

    print(f"\n{'=' * 62}\nDone. See outputs/ for the RPA and agent results.\n{'=' * 62}")

if __name__ == "__main__":
    main()
