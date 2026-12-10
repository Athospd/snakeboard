import csv

rows = list(csv.DictReader(open(snakemake.input[0], newline="")))
with open(snakemake.output["train"], "w", newline="") as ft, \
        open(snakemake.output["test"], "w", newline="") as fe:
    wt, we = csv.writer(ft), csv.writer(fe)
    wt.writerow(["x", "y"])
    we.writerow(["x", "y"])
    for i, r in enumerate(rows):
        (we if i % 4 == 3 else wt).writerow([r["x"], r["y"]])
