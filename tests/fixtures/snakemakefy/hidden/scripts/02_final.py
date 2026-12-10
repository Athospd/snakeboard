with open(snakemake.input[0]) as f:
    text = f.read()

with open(snakemake.output[0], "w") as f:
    f.write(text.upper())
