"""News Impact v1.1 run governance: protected hashes, append-only registry, git provenance."""
import hashlib
import json
import subprocess
from pathlib import Path

# Spec section 0 protected set, plus existing shared modules whose behavior must not change.
PROTECTED_GLOBS = (
    'method/engine.py', 'method/missing_returns.py', 'method/delisting_accounting.py',
    # Frozen Price-Only benchmark implementation, configuration and results.
    'experiments/intermediate_beta_neutral.py', 'experiments/intermediate_long_history.py', 'experiments/merge_beta_budget.py',
    'method/price_variants.py', 'method/monthly_long_only.py', 'method/signals.py', 'method/report.py',
    'data/collect.py', 'config/settings.json', 'result/experiments/intermediate_beta_neutral/**/*',
    # News-Only implementation, configuration and results.
    'method/news_directional.py', 'method/news_only_evaluation.py', 'method/news_only_reporting.py', 'method/news_method_a.py',
    'config/news_only_backtest.json', 'scripts/run_news_only_backtest.py', 'experiments/recalculate_news_method_a.py',
    'result/news_only/**/*',
    # Event diagnostics implementation and results.
    'method/news_event_returns.py', 'method/news_event_study.py', 'method/news_event_statistics.py', 'method/news_event_curves.py',
    'config/news_event_diagnostics.json', 'result/news_event_diagnostics/**/*',
    # Existing data/news modules reused read-only.
    'data/news/adapters.py', 'data/news/features.py', 'data/news/mapping.py', 'data/news/model.py', 'data/news/pit.py',
    'data/news/timestamps.py', 'data/news/history.py', 'data/news/sources.py', 'data/news/event_diagnostics.py',
)


def sha256_file(path, chunk=1 << 23):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(chunk), b''):
            h.update(block)
    return h.hexdigest()


def protected_hashes(root, globs=PROTECTED_GLOBS):
    root = Path(root)
    files = sorted({p for g in globs for p in root.glob(g) if p.is_file()})
    return {str(p.relative_to(root)): sha256_file(p) for p in files}


def compare_hashes(before, after):
    changed = sorted(k for k in before if k in after and before[k] != after[k])
    removed = sorted(set(before) - set(after))
    added = sorted(set(after) - set(before))
    return dict(files_checked=len(before), changed=changed, removed=removed, added=added,
                unchanged=not (changed or removed or added))


def git_state(root):
    run = lambda *a: subprocess.run(['git', *a], cwd=root, capture_output=True, text=True).stdout
    return dict(commit=run('rev-parse', 'HEAD').strip(), branch=run('rev-parse', '--abbrev-ref', 'HEAD').strip(),
                dirty=bool(run('status', '--porcelain').strip()), diff=run('diff', 'HEAD'),
                status=run('status', '--porcelain'))


def append_registry(path, entry):
    """Append exactly one JSON line. Existing lines are never rewritten."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False, sort_keys=True, default=str) + '\n')


def read_registry(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def cumulative_trials(path):
    return int(sum(int(e.get('trials_in_run', 0)) for e in read_registry(path)))


def cumulative_portfolio_trials(path):
    """Portfolio-level trials (Stage D books), counted separately from model trials (spec section 8)."""
    return int(sum(int(e.get('portfolio_trials_in_run', 0)) for e in read_registry(path) if e.get('record_type') is None))


def cumulative_trials_for(path, prefix):
    """Project-scoped trial count (run lines whose exp_id starts with `prefix`)."""
    return int(sum(int(e.get('trials_in_run', 0)) for e in read_registry(path)
                   if e.get('record_type') is None and str(e.get('exp_id', '')).startswith(prefix)))
