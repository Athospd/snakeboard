import csv

total = 0
with open(snakemake.input[0], newline="") as f:
    for r in csv.DictReader(f):
        total += int(r["x10"])

with open(snakemake.output[0], "w") as f:
    f.write(f"total: {total}\n")
