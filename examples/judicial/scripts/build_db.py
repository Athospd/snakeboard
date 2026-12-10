import csv
import json
import sqlite3
from pathlib import Path

con = sqlite3.connect(snakemake.output[0])
con.executescript(Path(snakemake.input["schema"]).read_text(encoding="utf-8"))
with open(snakemake.input["processes"], newline="",
          encoding="utf-8", errors="replace") as f:
    for r in csv.DictReader(f):
        con.execute("INSERT INTO processos VALUES (?, ?, ?, ?)",
                    (r["cnj"], r["court"], r["date"], r["theme"]))
for chunk_file in snakemake.input["chunks"]:
    cnj = Path(chunk_file).stem
    for c in json.loads(Path(chunk_file).read_text(
            encoding="utf-8", errors="replace")):
        con.execute("INSERT INTO trechos VALUES (?, ?, ?)",
                    (cnj, c["chunk"], c["body"]))
con.commit()
con.close()
