import csv

with open("data.csv", newline="") as f:
    rows = list(csv.DictReader(f))

with open("clean.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["x10"])
    for r in rows:
        w.writerow([int(r["x"]) * 10])
