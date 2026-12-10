import csv

with open(snakemake.input[0], newline="") as f:
    rows = list(csv.DictReader(f))

with open(snakemake.output[0], "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["x10"])
    for r in rows:
        w.writerow([int(r["x"]) * 10])
