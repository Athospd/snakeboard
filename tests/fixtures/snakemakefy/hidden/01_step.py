import csv

total = 0
with open("data.csv", newline="") as f:  # hidden read: not a rule input
    for r in csv.DictReader(f):
        total += int(r["x"])

with open("out.txt", "w") as f:
    f.write(f"total: {total}\n")
