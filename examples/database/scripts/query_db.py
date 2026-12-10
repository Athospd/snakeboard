import sqlite3

sql = open(snakemake.input["sql"]).read()
con = sqlite3.connect(snakemake.input["db"])
rows = con.execute(sql).fetchall()
with open(snakemake.output[0], "w") as f:
    f.write("model,mpg,cyl,hp\n")
    for r in rows:
        f.write(",".join(str(v) for v in r) + "\n")
