import csv
import json
import pickle

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score

rows = list(csv.DictReader(open(snakemake.input[0], newline="")))
X = np.array([[float(r["x1"]), float(r["x2"])] for r in rows])
y = np.array([int(r["y"]) for r in rows])
train = [i for i in range(len(rows)) if i % 4 != 3]
test = [i for i in range(len(rows)) if i % 4 == 3]

model = LogisticRegression(max_iter=200).fit(X[train], y[train])
with open(snakemake.output["model"], "wb") as f:
    pickle.dump(model, f)
acc = accuracy_score(y[test], model.predict(X[test]))
with open(snakemake.output["metrics"], "w") as f:
    json.dump({"accuracy": acc}, f)
