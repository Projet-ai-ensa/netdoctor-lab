"""Score models trained on the SYNTHETIC data against named REAL sessions. A reality check, not an evaluation.

    python ml/make_fake_data.py
    python ml/eval_synthetic_on_real.py --dataset data/real/windows_0.2.csv --sessions netdoctor-session-01 \
        --test-session netdoctor-session-03

Each method is fitted on the development part of the synthetic data (never its test session s5) and
scored on the real windows of --sessions. It shows how far the synthetic world is from the real one.
It says nothing about a model trained on real data.

The real test session must stay locked until the final run of train_real.py: pass it as --test-session and
the script refuses to run if --sessions names it. Name only development sessions.
"""
import argparse
import sys
import warnings

import pandas as pd

from baselines import majority, rules, scores
from load_data import load, split
from models import KINDS, fit, predict
from predict import MIN_PROBES

warnings.filterwarnings("ignore")

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--dataset", required=True, help="a real dataset CSV (schema 0.2)")
parser.add_argument("--sessions", required=True, nargs="+", help="real development sessions to score")
parser.add_argument("--test-session", nargs="+", default=[], help="real test sessions: refused if also named in --sessions")
parser.add_argument("--synthetic", default="ml/fake_windows.csv", help="the synthetic file written by make_fake_data.py")
args = parser.parse_args()

overlap = set(args.sessions) & set(args.test_session)
if overlap:
    sys.exit(f"Refused: {sorted(overlap)} is a test session. Keep it locked until the final run of train_real.py.")

real = pd.read_csv(args.dataset, keep_default_na=False, na_values=[""], dtype={"schema_version": str})
if set(real["schema_version"]) != {"0.2"}:
    sys.exit("Refused: every row must use schema 0.2")
real = real[real["session_id"].isin(args.sessions) & (real["phase"] == "steady")]
real = real[real["e2e_probes"] >= MIN_PROBES].reset_index(drop=True)
if real.empty:
    sys.exit(f"No steady windows with at least {MIN_PROBES} probes for sessions {args.sessions}")

synthetic_dev, _ = split(load(args.synthetic))
print(f"Trained on {len(synthetic_dev)} synthetic development windows; scored on {len(real)} real windows "
      f"of {', '.join(args.sessions)}\n")
methods = {"majority": majority, "rules (threshold from synthetic)": rules}
methods.update({kind: (lambda train, valid, k=kind: predict(fit(train, k), valid)) for kind in KINDS})
print(f"{'method':36}{'macro_f1':>9}{'false_alarm':>13}{'link_acc':>10}{'joint_acc':>11}")
for name, method in methods.items():
    s = scores(real, *method(synthetic_dev, real))
    print(f"{name:36}{s['macro_f1']:9.3f}{s['false_alarm_rate']:13.3f}{s['link_accuracy']:10.3f}{s['joint_accuracy']:11.3f}")
