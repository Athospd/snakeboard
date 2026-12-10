import json
from pathlib import Path

text = Path(snakemake.input[0]).read_text(encoding="utf-8", errors="replace")
paras = [p.strip() for p in text.split("\n\n") if p.strip()]
chunks = [{"chunk": i, "body": p[:400]} for i, p in enumerate(paras)]
open(snakemake.output[0], "w", encoding="utf-8").write(
    json.dumps(chunks, ensure_ascii=False))
