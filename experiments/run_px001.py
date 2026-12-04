"""PX-001 entry (research/PX_001_SPEC.md v1.0). Each step card runs once.

  python experiments/run_px001.py --card config/price/PX-001-S2.yaml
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
    if not [e for e in gov.read_registry(REGISTRY) if e.get('record_type') == 'registration' and e.get('exp_id') == card.get('registration_exp_id', card['exp_id'])]:
        raise SystemExit('No registration record for this card in the registry')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out = ROOT / 'result/price' / f"{card['exp_id']}_{stamp}"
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
        if card.get('driver') == 'px_v11':
            from experiments.px_v11 import run_step as run
        else:
            from experiments.px001 import run_step as run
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
                if card.get('driver') == 'px_v11':
                    from experiments.px_v11 import write_report
                else:
                    from experiments.px001 import write_report
                (out / 'run_notes.json').write_text(json.dumps(notes, indent=1, default=str, ensure_ascii=False))
                write_report(out, card, notes, integrity, git)
            except Exception:
                status = 'failed_reporting'
                (out / 'error.txt').write_text(traceback.format_exc())
        metrics = {}
        if results is not None:
            m = results['metrics']
            full = m[m.period.eq('2010_2025')]
            metrics = dict(runs=results['records'], full_period={r.series: dict(cagr=r.cagr, sharpe=r.sharpe, active_return=getattr(r, 'active_return', None),
                                                                                information_ratio=getattr(r, 'information_ratio', None)) for r in full.itertuples()})
        gov.append_registry(REGISTRY, {**entry, 'status': status, 'metrics': metrics,
                                       'decision': (json.dumps(results.get('decisions'), ensure_ascii=False, default=str) if results is not None and results.get('decisions')
                                                    else 'descriptive_complete_not_a_decision_input' if results is not None else f'run_{status}'),
                                       'protected_unchanged': integrity['unchanged']})
    print(json.dumps(dict(output=str(out), runs=results['records']), indent=1, ensure_ascii=False, default=str))


if __name__ == '__main__':
    main()
