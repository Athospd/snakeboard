import sys

# The job's log file, passed by the shell rule. (Snakemake's own shell
# redirection does not reliably land stdout in the log on every
# platform, so the failing command writes it itself.)
open(sys.argv[1], "w").write("oops from shell\n")
print("oops from shell")
print("oops from shell", file=sys.stderr)
sys.exit(3)
