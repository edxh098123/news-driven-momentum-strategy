"""News Impact Stage C: the pre-registered walk-forward model family (spec section 5; v1.3 adds C-S0, V3).

Every fitted quantity (winsor bounds, scaling, Ridge alpha, LightGBM tree count) comes from the
training window only. Out-of-sample data are never used to choose a model or parameter.
"""
import json
import numpy as np
import pandas as pd
from method.news_impact_events import ITEMS_FIXED
from method.news_impact_features import training_mask, TRAIN_HORIZON, EMBARGO

LGB_PARAMS = dict(objective='regression', num_leaves=15, learning_rate=0.03, min_data_in_leaf=200, feature_fraction=0.8,
                  bagging_fraction=0.8, bagging_freq=1, seed=417, deterministic=True, force_row_wise=True, num_threads=4,
                  verbose=-1)
MAX_ROUNDS = 3000
EARLY_STOPPING_ROUNDS = 100
VALIDATION_FRACTION = 0.2
RIDGE_ALPHAS = (0.1, 1.0, 10.0, 100.0, 1000.0, 10000.0)
RIDGE_FOLDS = 4
OOS_YEARS = tuple(range(2020, 2026))
TRAIN_START = '2016-01-01'
HORIZONS = (5, 21, 63)

SUE = ['sue_eps_pit', 'sue_rev', 'surprise_agree', 'sue_lag1', 'n_consec_beat', 'n_analysts', 'forecast_disp']
SHOCK = ['ar01', 'sar01', 'abn_vol01', 'runup']
STATE = ['mom_1m', 'mom_3m', 'mom_6m', 'mom_12_1', 'sigma_idio', 'beta', 'log_size_lag', 'amihud21', 'dollar_volume_median60',
         'abn_turnover21', 'days_since_last_same_group', 'days_to_next_expected_earnings']
MACRO_STATE = ['mkt_day_ret', 'x_macro_overlap', 'recent_policy_shock_2y', 'recent_nfp_shock_mkt', 'has_recent_fomc', 'has_recent_nfp']
EVENT = (['kind_earnings', 'kind_earnings_202_only', 'kind_8k_other', 'n_adjacent_202'] +
         ['item_' + i.replace('.', '_') for i in ITEMS_FIXED] + ['timing_BMO', 'timing_intraday', 'timing_AMC', 'timing_non_trading_day'])
CATEGORICAL = ['sic2', 'agree_state']
X = ['x_cnt_abn_pre', 'x_ess_frac_pre', 'x_ess_mean_pre', 'x_ess_disp_pre', 'x_ess_missing_pre', 'x_cnt_abn_rxn', 'x_ess_frac_rxn',
     'x_ess_mean_rxn', 'x_ess_disp_rxn', 'x_ess_missing_rxn', 'x_overlap', 'x_days_since']
PROFILE = ['prof_n', 'prof_abs_sar', 'prof_cont21', 'prof_rev_freq']
BASE = SUE + SHOCK + STATE + MACRO_STATE + EVENT
ML_STATE = ['mom_1m', 'mom_3m', 'mom_6m', 'mom_12_1', 'sigma_idio', 'beta', 'log_size_lag', 'amihud21', 'dollar_volume_median60',
            'abn_turnover21']

MODELS = {
    'C-S0': dict(sample='corporate', kind='lgbm', numeric=STATE, categorical=['sic2']),   # v1.3 V3: pre-event state only
    'C-R0': dict(sample='corporate', kind='ols', numeric=['sar01'], categorical=[]),
    'C-R1': dict(sample='earnings', kind='ols', numeric=SUE, categorical=[]),
    'C-L': dict(sample='corporate', kind='ridge', numeric=BASE, categorical=CATEGORICAL),
    'C-G': dict(sample='corporate', kind='lgbm', numeric=BASE, categorical=CATEGORICAL),
    'C-GX': dict(sample='corporate', kind='lgbm', numeric=BASE + X, categorical=CATEGORICAL),
    'C-GXP': dict(sample='corporate', kind='lgbm', numeric=BASE + X + PROFILE, categorical=CATEGORICAL),
    'M-L': dict(sample='macro', kind='ols', numeric=['is_M1', 'shock_M1', 'shock_M2', 'expo_M1', 'expo_M2', 'expo_x_shock_M1',
                                                       'expo_x_shock_M2'] + ML_STATE, categorical=[]),
}

V12_FAMILY = ('C-R0', 'C-R1', 'C-L', 'C-G', 'C-GX', 'C-GXP', 'M-L')    # NI-C-001/002 (cards without models.family)


def prepare(fp):
    """Derived model columns; no information beyond the Stage B features."""
    f = fp.copy()
    for k in ('earnings', 'earnings_202_only', '8k_other'):
        f['kind_' + k] = f.event_kind.eq(k).astype(float).where(f['class'].eq('corporate'))
    f['n_adjacent_202'] = (pd.to_numeric(f['n_adjacent_202'], errors='coerce').fillna(0.0) if 'n_adjacent_202' in f
                           else 0.0)
    m1, m2 = f.event_code.eq('M1'), f.event_code.eq('M2')
    f['is_M1'] = m1.astype(float)
    f['shock_M1'] = np.where(m1, f.policy_shock_2y, 0.0)
    f['shock_M2'] = np.where(m2, f.nfp_shock_mkt, 0.0)
    f['expo_M1'] = np.where(m1, f.beta_policy, 0.0)
    f['expo_M2'] = np.where(m2, f.beta_nfp, 0.0)
    f['expo_x_shock_M1'] = f.expo_M1 * f.shock_M1
    f['expo_x_shock_M2'] = f.expo_M2 * f.shock_M2
    for c in ('shock_M1', 'shock_M2', 'expo_M1', 'expo_M2', 'expo_x_shock_M1', 'expo_x_shock_M2'):
        bad = (m1 if c.endswith('M1') else m2) & ~np.isfinite(f[c].astype(float))
        f.loc[bad, c] = np.nan
    f['agree_state'] = f.agree_state.astype(object)
    return f


def sample_mask(f, sample):
    if sample == 'corporate':
        return f['class'].eq('corporate')
    if sample == 'earnings':
        return f.event_kind.eq('earnings')
    if sample == 'macro':
        return f['class'].eq('macro')
    if sample == 'pseudo':
        return f['class'].eq('pseudo')
    raise ValueError(sample)


class LinearPrep:
    """Training-window winsorization (1/99), standardization, mean-imputation + missing indicators, one-hot."""

    def fit(self, X, numeric, categorical):
        self.numeric, self.categorical = list(numeric), list(categorical)
        x = X[self.numeric].astype(float)
        self.lo, self.hi = x.quantile(.01), x.quantile(.99)
        xc = x.clip(self.lo, self.hi, axis=1)
        self.mu, self.sd = xc.mean(), xc.std().replace(0, 1).fillna(1)
        self.missing = [c for c in self.numeric if x[c].isna().any()]
        self.levels = {c: sorted(X[c].dropna().astype(str).unique()) for c in self.categorical}
        return self

    def transform(self, X):
        x = X[self.numeric].astype(float).clip(self.lo, self.hi, axis=1)
        z = ((x - self.mu) / self.sd).fillna(0.0)
        parts = [z]
        if self.missing:
            parts.append(X[self.missing].isna().astype(float).add_suffix('_missing'))
        for c in self.categorical:
            v = X[c].astype(str).where(X[c].notna())
            parts.append(pd.DataFrame({f'{c}={lv}': (v == lv).astype(float) for lv in self.levels[c][1:]}, index=X.index))
        return pd.concat(parts, axis=1)

    def columns(self):
        cols = list(self.numeric) + [c + '_missing' for c in self.missing]
        for c in self.categorical:
            cols += [f'{c}={lv}' for lv in self.levels[c][1:]]
        return cols


def _time_blocks(day_idx, k):
    """k+1 contiguous time blocks of the training window by session index."""
    lo, hi = day_idx.min(), day_idx.max() + 1
    edges = np.linspace(lo, hi, k + 2)
    return np.clip(np.searchsorted(edges, day_idx, side='right') - 1, 0, k)


def ridge_alpha(Xz, y, day_idx, exec_idx):
    """Expanding time-series CV inside the training window; validation folds are embargoed."""
    from sklearn.linear_model import Ridge
    blocks = _time_blocks(day_idx, RIDGE_FOLDS)
    scores = {}
    for a in RIDGE_ALPHAS:
        mse = []
        for k in range(1, RIDGE_FOLDS + 1):
            val = blocks == k
            if not val.any():
                continue
            start = day_idx[val].min()
            tr = (blocks < k) & training_mask(exec_idx, start)
            if tr.sum() < 100:
                continue
            m = Ridge(alpha=a).fit(Xz[tr], y[tr])
            mse.append(float(np.mean((m.predict(Xz[val]) - y[val]) ** 2)))
        scores[a] = float(np.mean(mse)) if mse else np.inf
    best = min(scores, key=scores.get)
    return best, scores


def lgbm_fit(X, y, day_idx, exec_idx, categorical):
    """Early stopping on the last 20% of the training window's time span; refit on the full window."""
    import lightgbm as lgb
    span_start = day_idx.min() + (1 - VALIDATION_FRACTION) * (day_idx.max() - day_idx.min())
    val = day_idx >= span_start
    tr = ~val & training_mask(exec_idx, int(np.ceil(span_start)))
    dtr = lgb.Dataset(X[tr], y[tr], categorical_feature=categorical, free_raw_data=False)
    dva = lgb.Dataset(X[val], y[val], categorical_feature=categorical, reference=dtr, free_raw_data=False)
    probe = lgb.train(LGB_PARAMS, dtr, num_boost_round=MAX_ROUNDS, valid_sets=[dva],
                      callbacks=[lgb.early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)])
    rounds = max(int(probe.best_iteration or 1), 1)
    full = lgb.train(LGB_PARAMS, lgb.Dataset(X, y, categorical_feature=categorical), num_boost_round=rounds)
    return full, dict(best_iteration=rounds, early_stop_train_rows=int(tr.sum()), early_stop_val_rows=int(val.sum()))


def _lgb_frame(f, spec, cat_maps):
    X = f[spec['numeric']].astype(float).copy()
    for c in spec['categorical']:
        X[c] = f[c].astype(str).where(f[c].notna()).map(cat_maps[c]).astype(float)
    return X


def fit_predict(train, test, spec, label):
    """Fit one model on `train` and predict `test`. Returns predictions, artifact dict, importance frame."""
    y = train[label].to_numpy(float)
    if spec['kind'] in ('ols', 'ridge'):
        from sklearn.linear_model import LinearRegression, Ridge
        prep = LinearPrep().fit(train, spec['numeric'], spec['categorical'])
        Xtr, Xte = prep.transform(train), prep.transform(test)
        if spec['kind'] == 'ols':
            m, extra = LinearRegression().fit(Xtr.to_numpy(), y), {}
        else:
            a, scores = ridge_alpha(Xtr.to_numpy(), y, train.idx.to_numpy(), train.exec_idx.to_numpy())
            m, extra = Ridge(alpha=a).fit(Xtr.to_numpy(), y), dict(alpha=a, cv_mse={str(k): v for k, v in scores.items()})
        coef = pd.Series(m.coef_, index=prep.columns())
        art = dict(kind=spec['kind'], intercept=float(m.intercept_), coef=coef.to_dict(), **extra,
                   prep=dict(lo=prep.lo.to_dict(), hi=prep.hi.to_dict(), mu=prep.mu.to_dict(), sd=prep.sd.to_dict(),
                             levels=prep.levels))
        imp = coef.abs().rename('importance').reset_index().rename(columns={'index': 'feature'})
        return m.predict(Xte.to_numpy()), art, imp
    cat_maps = {c: {lv: i for i, lv in enumerate(sorted(train[c].dropna().astype(str).unique()))} for c in spec['categorical']}
    Xtr, Xte = _lgb_frame(train, spec, cat_maps), _lgb_frame(test, spec, cat_maps)
    model, extra = lgbm_fit(Xtr, y, train.idx.to_numpy(), train.exec_idx.to_numpy(), spec['categorical'])
    imp = pd.DataFrame(dict(feature=model.feature_name(), importance=model.feature_importance('gain'),
                            splits=model.feature_importance('split')))
    art = dict(kind='lgbm', params=LGB_PARAMS, **extra, model_text=model.model_to_string(), categories=cat_maps)
    return model.predict(Xte), art, imp


def walk_forward(f, sessions, model, horizon, label=None, years=OOS_YEARS, train_start=TRAIN_START, sample=None):
    """Expanding-window yearly retraining; training at January 1 of year Y uses only matured labels."""
    spec = MODELS[model]
    label = label or f'y{horizon}'
    base = sample_mask(f, sample or spec['sample']) & f.model_eligible.astype(bool)
    preds, arts, imps, train_audit = [], {}, [], []
    for Y in years:
        T = int(sessions.searchsorted(pd.Timestamp(f'{Y}-01-01')))
        tr_mask = base & (f.day0 >= pd.Timestamp(train_start)) & np.isfinite(f[label].astype(float)) & training_mask(
            f.exec_idx.to_numpy(), T)
        te_mask = base & f.day0.dt.year.eq(Y)
        train, test = f[tr_mask], f[te_mask]
        p, art, imp = fit_predict(train, test, spec, label)
        preds.append(pd.DataFrame(dict(event_id=test.event_id.to_numpy(), model=model, horizon=horizon, oos_year=Y, prediction=p)))
        arts[Y] = art
        imps.append(imp.assign(model=model, horizon=horizon, oos_year=Y))
        train_audit.append(dict(model=model, horizon=horizon, oos_year=Y, train_cutoff_session=str(sessions[T].date()),
                                train_rows=int(len(train)), test_rows=int(len(test)),
                                max_train_exec_plus_63_plus_5=int((train.exec_idx + TRAIN_HORIZON + EMBARGO).max()), cutoff_idx=T,
                                train_first_day0=str(train.day0.min().date()), train_last_day0=str(train.day0.max().date())))
    return pd.concat(preds, ignore_index=True), arts, pd.concat(imps, ignore_index=True), pd.DataFrame(train_audit)


def save_artifacts(arts, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({str(k): v for k, v in arts.items()}, default=str))
