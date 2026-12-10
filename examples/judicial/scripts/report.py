import sqlite3

con = sqlite3.connect(snakemake.input["db"])
rows = con.execute(
    "SELECT p.cnj, p.theme, COUNT(t.chunk) FROM processos p "
    "LEFT JOIN trechos t ON t.cnj = p.cnj GROUP BY p.cnj ORDER BY p.cnj").fetchall()
body = "".join(f"<tr><td>{c}</td><td>{t}</td><td>{n}</td></tr>" for c, t, n in rows)
open(snakemake.output[0], "w", encoding="utf-8").write(
    f"<html><head><title>Judicial processes</title></head><body>"
    f"<h1>Judicial processes</h1><table>{body}</table></body></html>")
