"""Trains and tests the low-iron model on NHANES, a public US health survey.

Run:  python model/train.py
It downloads the public files from the CDC, prints the scores and writes app/model.json.

Women 18 to 49, not pregnant. Target: ferritin below 30 ng/mL.
Choices (model type, cut-off) are made on the training women only.
The 2021-23 survey is kept aside and scored once, at the end.
"""
import json
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

ROOT = Path(__file__).parent
DATA = ROOT / "data"
BASE = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public"
TRAIN = {"2015-16": ("2015", "{}_I"), "2017-20": ("2017", "P_{}")}
TEST = {"2021-23": ("2021", "{}_L")}
FEATURES = ["age", "hb", "mcv", "mch", "rdw"]
COLUMNS = {"RIDAGEYR": "age", "LBXHGB": "hb", "LBXMCVSI": "mcv", "LBXMCHSI": "mch",
           "LBXRDW": "rdw", "LBXFER": "ferritin"}
SEED = 7
TARGET_CAUGHT = 0.80  # choose the cut-off that catches 80% of low-iron women with normal Hb, in training


def fetch(year, name):
    path = DATA / f"{name}.xpt"
    if not path.exists():
        DATA.mkdir(exist_ok=True)
        urllib.request.urlretrieve(f"{BASE}/{year}/DataFiles/{name}.xpt", path)
    return pd.read_sas(path, format="xport")


def women(surveys):
    parts = []
    for label, (year, pattern) in surveys.items():
        d = fetch(year, pattern.format("DEMO"))
        for table in ("CBC", "FERTIN"):
            d = d.merge(fetch(year, pattern.format(table)), on="SEQN", suffixes=("", "_dup"))
        d = d[(d.RIAGENDR == 2) & d.RIDAGEYR.between(18, 49) & (d.RIDEXPRG != 1)]
        d = d.rename(columns=COLUMNS)[list(COLUMNS.values())].dropna()
        print(f"{label}: {len(d)} women, {(d.ferritin < 30).mean():.0%} with ferritin below 30")
        parts.append(d)
    return pd.concat(parts, ignore_index=True)


def score(y, p, cut):
    flag = p >= cut
    return {"women": int(len(y)), "low_iron": int(y.sum()), "auc": round(float(roc_auc_score(y, p)), 3),
            "caught": int((flag & y).sum()), "missed": int((~flag & y).sum()),
            "false_alarms": int((flag & ~y).sum()), "correctly_clear": int((~flag & ~y).sum())}


def main():
    train, test = women(TRAIN), women(TEST)
    y = (train.ferritin < 30).to_numpy()
    normal = (train.hb >= 12).to_numpy()
    models = {
        "logistic regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "xgboost": XGBClassifier(n_estimators=200, max_depth=3, learning_rate=0.04, subsample=0.8,
                                 min_child_weight=10, random_state=SEED, n_jobs=2),
    }
    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)
    out_of_fold = {n: cross_val_predict(m, train[FEATURES], y, cv=cv, method="predict_proba")[:, 1]
                   for n, m in models.items()}
    cv_auc = {n: round(float(roc_auc_score(y[normal], p[normal])), 3) for n, p in out_of_fold.items()}
    print("Cross-validated AUC, women with Hb 12+:", cv_auc)

    # The site uses logistic regression: five weights anyone can read. XGBoost is the comparison.
    pick = "logistic regression"
    p = out_of_fold[pick]
    cut = float(np.quantile(p[normal & y], 1 - TARGET_CAUGHT))
    model = models[pick].fit(train[FEATURES], y)
    xgb = models["xgboost"].fit(train[FEATURES], y)

    ty = (test.ferritin < 30).to_numpy()
    tp = model.predict_proba(test[FEATURES])[:, 1]
    tn = (test.hb >= 12).to_numpy()
    xp = xgb.predict_proba(test[FEATURES])[:, 1]
    metrics = {
        "model": pick, "train_women": int(len(train)), "train_surveys": list(TRAIN), "test_survey": list(TEST)[0],
        "cv_auc_normal_hb": cv_auc,
        "normal_hb": score(ty[tn], tp[tn], cut), "all": score(ty, tp, cut),
        "xgboost_test_auc_normal_hb": round(float(roc_auc_score(ty[tn], xp[tn])), 3),
        "hb_alone_test_auc_normal_hb": round(float(roc_auc_score(ty[tn], -test.hb[tn])), 3),
    }
    scaler, lr = model[0], model[1]
    out = {"features": FEATURES, "mean": dict(zip(FEATURES, scaler.mean_)), "scale": dict(zip(FEATURES, scaler.scale_)),
           "coef": dict(zip(FEATURES, lr.coef_[0])), "intercept": float(lr.intercept_[0]), "threshold": cut,
           "metrics": metrics}
    (ROOT.parent / "app" / "model.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(metrics, indent=1))


if __name__ == "__main__":
    main()
