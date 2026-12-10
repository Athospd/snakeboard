import json
from pathlib import Path

import cmdstanpy

exe = Path(snakemake.output["exe"])
outdir = exe.with_suffix(".out")
outdir.mkdir(parents=True, exist_ok=True)
model = cmdstanpy.CmdStanModel(
    stan_file=snakemake.input["model"], exe_file=str(exe))
data = json.load(open(snakemake.input["data"]))
fit = model.sample(data=data, chains=2, parallel_chains=2,
                   iter_warmup=500, iter_sampling=1000, seed=42,
                   output_dir=str(outdir))
summary = fit.summary()
summary.to_csv(snakemake.output["summary"], index=False)
max_rhat = float(summary["R_hat"].max()) if "R_hat" in summary else float("nan")
with open(snakemake.output["diag"], "w") as f:
    f.write(f"max_rhat: {max_rhat}\n")
