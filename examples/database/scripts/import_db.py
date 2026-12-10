import csv
import sqlite3

con = sqlite3.connect(snakemake.output[0])
con.execute("CREATE TABLE cars (model TEXT, mpg REAL, cyl INTEGER, hp INTEGER)")
with open(snakemake.input[0], newline="") as f:
    for r in csv.DictReader(f):
        con.execute("INSERT INTO cars VALUES (?, ?, ?, ?)",
                    (r["model"], float(r["mpg"]), int(r["cyl"]), int(r["hp"])))
con.commit()
con.close()
