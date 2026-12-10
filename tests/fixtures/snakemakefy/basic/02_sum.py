import csv

total = 0
with open("clean.csv", newline="") as f:
    for r in csv.DictReader(f):
        total += int(r["x10"])

with open("total.txt", "w") as f:
    f.write(f"total: {total}\n")
