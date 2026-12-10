import csv
import json

train = [(float(r["x"]), float(r["y"]))
         for r in csv.DictReader(open(snakemake.input["train"], newline=""))]
test = [(float(r["x"]), float(r["y"]))
        for r in csv.DictReader(open(snakemake.input["test"], newline=""))]

mx = sum(x for x, _ in train) / len(train)
my = sum(y for _, y in train) / len(train)
slope = sum((x - mx) * (y - my) for x, y in train) / sum((x - mx) ** 2 for x, _ in train)
intercept = my - slope * mx
rmse = (sum((y - (slope * x + intercept)) ** 2 for x, y in test) / len(test)) ** 0.5

with open(snakemake.output["metrics"], "w") as f:
    json.dump({"rmse": rmse, "slope": slope, "intercept": intercept}, f)
html = (f"<html><head><title>Train/test report</title></head><body>"
        f"<h1>Train/test report</h1><p>RMSE: {rmse:.4f}</p></body></html>")
open(snakemake.output["report"], "w").write(html)
