import csv
import sys

rows = list(csv.DictReader(open(sys.argv[1], newline="")))
mean = sum(float(r["ozone"]) for r in rows) / len(rows)
body = "".join(f"<tr><td>{r['day']}</td><td>{r['ozone']}</td></tr>" for r in rows)
html = (f"<html><head><title>Air quality</title></head><body>"
        f"<h1>Air quality</h1><p>mean ozone: {mean}</p>"
        f"<table>{body}</table></body></html>")
open(sys.argv[2], "w").write(html)
