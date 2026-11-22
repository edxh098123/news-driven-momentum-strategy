"""Latency Diagnostic entry (research/LATENCY_DIAGNOSTIC_SPEC.md). Descriptive only; no model, no portfolio.

  python experiments/run_latency.py --card config/latency/LT-001.yaml
"""
import argparse
import json
import logging
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from method import news_impact_governance as gov  # noqa: E402

REGISTRY = ROOT / 'experiments/registry.jsonl'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--card', required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    card_path = ROOT / args.card
    card = yaml.safe_load(card_path.read_text())
    if gov.sha256_file(ROOT / card['spec']['path']) != card['spec']['sha256']:
        raise SystemExit('Spec file hash differs from the experiment card; register a new spec version first.')
    if not [e for e in gov.read_registry(REGISTRY) if e.get('record_type') == 'registration' and e.get('exp_id') == card['exp_id']]:
        raise SystemExit('No registration record for this card in the registry')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out = ROOT / 'result/latency' / f"{card['exp_id']}_{stamp}"
    out.mkdir(parents=True, exist_ok=False)
    git = gov.git_state(ROOT)
    if git['dirty']:
        (out / 'git_dirty.diff').write_text(git['status'] + '\n' + git['diff'])
    before = gov.protected_hashes(ROOT)
    (out / 'protected_before.json').write_text(json.dumps(before, indent=1))
    prefix = card['exp_id'].split('-')[0] + '-'
    entry = dict(exp_id=card['exp_id'], project=card.get('project'), parent=card.get('parent'), timestamp=stamp, git_commit=git['commit'],
                 git_dirty=git['dirty'], config_sha256=gov.sha256_file(card_path), stage=card.get('stage'), variants=[], sample=card.get('sample'),
                 trials_in_run=int(card.get('trials_in_run', 0)),
                 cumulative_trials=gov.cumulative_trials_for(REGISTRY, prefix) + int(card.get('trials_in_run', 0)),
                 cumulative_trials_scope=f'{prefix} runs only', results_seen_before_design=bool(card.get('results_seen_before_design', False)),
                 output=str(out.relative_to(ROOT)))
    notes, status, results = {}, 'failed', None
    try:
        from experiments.latency_lt import run
        results, notes = run(card, out, notes)
        status = 'completed'
    except KeyboardInterrupt:
        status = 'interrupted'
        raise
    except Exception:
        (out / 'error.txt').write_text(traceback.format_exc())
        raise
    finally:
        after = gov.protected_hashes(ROOT)
        integrity = gov.compare_hashes(before, after)
        (out / 'protected_after.json').write_text(json.dumps(after, indent=1))
        (out / 'protected_integrity.json').write_text(json.dumps(integrity, indent=1))
        if results is not None:
            try:
                from experiments.latency_lt import write_report
                (out / 'run_notes.json').write_text(json.dumps(notes, indent=1, default=str, ensure_ascii=False))
                write_report(out, card, notes, integrity, git)
            except Exception:
                status = 'failed_reporting'
                (out / 'error.txt').write_text(traceback.format_exc())
        dec = results['decision'] if results else None
        metrics = {} if dec is None else dict(decision_cells={k: dict(mean=v['mean'], ci_low=v['ci_low'], ci_high=v['ci_high']) for k, v in dec['cells'].items()},
                                              rule_A=dec['rule_A'], rule_B_cells=dec['rule_B_cells'], rule_C_cells=dec['rule_C_cells'],
                                              bh_significant=int((results['cells'].p_bh < .05).sum()))
        gov.append_registry(REGISTRY, {**entry, 'status': status, 'metrics': metrics,
                                       'decision': ('; '.join(dec['conclusions']) if dec else f'run_{status}'),
                                       'protected_unchanged': integrity['unchanged']})
    print(json.dumps(dict(output=str(out), conclusions=results['decision']['conclusions']), indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
