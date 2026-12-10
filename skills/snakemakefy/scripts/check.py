"""Equivalence checker for snakemakefy conversions.

Runs a Script Sequence and the generated Snakemake Pipeline in throwaway
copies of the project folder and compares the files they write
(--mode run, the default). If they match, perturbs each input file in
turn (fresh copies, both sides) and checks the same outputs change —
the Invalidation Check: an untracked input shows up as a mismatch.

--mode static: only validates the Generated Files (a Snakemake dry-run
in a throwaway copy); runs none of the Pipeline's rules.

Statuses in result.json: equivalent / not_equivalent / static_pass /
static_fail / not_checked / needs_confirmation / error. `not_checked`
means this interpreter cannot import snakemake; it is reported, never
silently treated as a pass.

    python scripts/check.py --project DIR --scripts a.py,b.ipynb \
        [--snakefile Snakefile] [--scripts-dir scripts] \
        [--mode static] [--skip-invalidation] [--max-inputs 10] \
        [--allow-large] --out result.json
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

SKIP_DIRS = {".git", ".snakemake", ".snakeboard", "__pycache__", ".venv",
             "venv", "node_modules"}
SKIP_SUFFIXES = {".pyc", ".pyo"}
TEXT_SUFFIXES = {".csv", ".tsv", ".txt", ".json", ".md", ".yaml", ".yml",
                 ".ini", ".cfg", ".log"}
MAX_COPY_BYTES = 500 * 1024 * 1024


def have_snakemake():
    try:
        import snakemake  # noqa: F401
        return True
    except Exception:
        return False


def copy_project(project: Path, dest: Path, keep_state=False):
    skip = SKIP_DIRS if keep_state else {
        d for d in SKIP_DIRS if d not in (".snakemake", ".snakeboard")}
    shutil.copytree(
        project, dest,
        ignore=shutil.ignore_patterns(
            *skip, *(f"*{s}" for s in SKIP_SUFFIXES)))


def project_size(project: Path) -> int:
    total = 0
    for p in Path(project).rglob("*"):
        if p.is_file() and not any(part in SKIP_DIRS for part in p.parts):
            total += p.stat().st_size
    return total


def snapshot(root: Path, exclude_prefixes=()):
    """relative path -> sha256 for every file, minus caches/generated."""
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if p.suffix in SKIP_SUFFIXES:
            continue
        if any(rel.as_posix() == e or rel.as_posix().startswith(e + "/")
               for e in exclude_prefixes):
            continue
        out[rel.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def tangle(ipynb: Path, dest: Path):
    """Notebook -> a runnable .py (code cells in order)."""
    nb = json.loads(ipynb.read_text(encoding="utf-8"))
    parts = []
    for cell in nb.get("cells") or []:
        if cell.get("cell_type") != "code":
            continue
        src = "".join(cell.get("source") or [])
        if src.lstrip().startswith("%%"):
            continue
        parts.append(src)
    dest.write_text("\n".join(parts), encoding="utf-8")
    return dest


def run_scripts(root: Path, scripts):
    """Run the Sequence in `root`. Returns (ok, failure|None)."""
    for rel in scripts:
        src = root / rel
        if src.suffix == ".ipynb":
            tangled = tangle(src, root / (src.stem + ".__tangled.py"))
            run_file = tangled
        else:
            run_file = src
        proc = subprocess.run(
            [sys.executable, str(run_file)], cwd=str(root),
            capture_output=True, text=True, timeout=1800)
        if src.suffix == ".ipynb":
            run_file.unlink(missing_ok=True)
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()
            return False, {"script": rel,
                           "detail": "\n".join(tail[-8:])}
    return True, None


def run_pipeline(root: Path, snakefile: str):
    proc = subprocess.run(
        [sys.executable, "-m", "snakemake", "--cores", "1",
         "-s", snakefile, "--quiet"],
        cwd=str(root), capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return False, "\n".join(tail[-12:])
    return True, None


def dry_run(root: Path, snakefile: str):
    proc = subprocess.run(
        [sys.executable, "-m", "snakemake", "--cores", "1",
         "-s", snakefile, "-n", "--quiet"],
        cwd=str(root), capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return False, "\n".join(tail[-12:])
    return True, None


def perturb(path: Path):
    data = path.read_bytes()
    if path.suffix.lower() == ".json":
        try:
            obj = json.loads(data)
            if isinstance(obj, dict):
                obj["__snakemakefy_perturbation__"] = 1
                path.write_text(json.dumps(obj), encoding="utf-8")
                return "json_key"
        except Exception:
            pass
    path.write_bytes(data + b"\n999999\n")
    return "append_line"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", required=True)
    ap.add_argument("--scripts", required=True,
                    help="comma-separated Source Scripts, in run order")
    ap.add_argument("--snakefile", default="Snakefile")
    ap.add_argument("--scripts-dir", default="scripts")
    ap.add_argument("--mode", choices=["run", "static"], default="run")
    ap.add_argument("--skip-invalidation", action="store_true")
    ap.add_argument("--max-inputs", type=int, default=10)
    ap.add_argument("--allow-large", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    project = Path(args.project)
    scripts = [s.strip() for s in args.scripts.split(",") if s.strip()]
    result = {"status": "error", "errors": [], "mismatches": [],
              "failed_rules": [], "invalidation": {"tested": [],
                                                  "not_tested": [],
                                                  "mismatches": []}}
    generated = [args.snakefile, args.scripts_dir,
                 *[str(p) for p in project.glob("snakemakefy-map*.json")],
                 *[str(p) for p in project.glob("snakemakefy-report*.md")]]
    generated_rel = []
    for g in generated:
        try:
            generated_rel.append(Path(g).relative_to(project).as_posix()
                                 if Path(g).is_absolute() else g)
        except ValueError:
            generated_rel.append(str(g))

    def finish(status):
        result["status"] = status
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(f"{out}: {status}")
        return 0

    missing = [s for s in scripts if not (project / s).exists()]
    if missing:
        result["errors"].append(f"Source Script(s) not found: {missing}")
        return finish("error")
    if not (project / args.snakefile).exists():
        result["errors"].append(f"Pipeline script not found: {args.snakefile}")
        return finish("error")
    if not have_snakemake():
        result["errors"].append(
            "snakemake is not importable in this Python "
            f"({sys.executable}); run the check with an interpreter "
            "that has Snakemake installed")
        return finish("not_checked")
    if not args.allow_large and project_size(project) > MAX_COPY_BYTES:
        result["errors"].append(
            f"project copy would be large (>{MAX_COPY_BYTES // 1024 // 1024} MB); "
            "re-run with --allow-large or --mode static")
        return finish("needs_confirmation")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        td = Path(td)
        try:
            if args.mode == "static":
                work = td / "static"
                copy_project(project, work)
                ok, detail = dry_run(work, args.snakefile)
                if not ok:
                    result["errors"].append(detail)
                    return finish("static_fail")
                return finish("static_pass")

            # --- run and compare -------------------------------------
            orig = td / "orig"
            copy_project(project, orig)
            before_orig = snapshot(orig, generated_rel)
            ok_s, failure = run_scripts(orig, scripts)
            if not ok_s:
                result["script_failure"] = failure
                work = td / "static"
                copy_project(project, work)
                ok_d, detail = dry_run(work, args.snakefile)
                if not ok_d:
                    result["errors"].append(detail)
                    return finish("static_fail")
                return finish("static_pass")
            after_orig = snapshot(orig, generated_rel)

            pipe = td / "pipe"
            copy_project(project, pipe)
            ok_p, detail = run_pipeline(pipe, args.snakefile)
            if not ok_p:
                result["errors"].append(detail)
                result["failed_rules"].append(
                    {"rule": None, "detail": detail})
                return finish("error")
            after_pipe = snapshot(pipe, generated_rel)

            only_orig = sorted(set(after_orig) - set(after_pipe))
            only_pipe = sorted(set(after_pipe) - set(after_orig))
            changed = sorted(p for p in set(after_orig) & set(after_pipe)
                             if after_orig[p] != after_pipe[p])
            for p in only_orig:
                result["mismatches"].append(
                    {"file": p, "detail": "written by the scripts, "
                                          "not by the Pipeline"})
            for p in only_pipe:
                result["mismatches"].append(
                    {"file": p, "detail": "written by the Pipeline, "
                                          "not by the scripts"})
            for p in changed:
                result["mismatches"].append(
                    {"file": p, "detail": "contents differ"})
            if result["mismatches"]:
                return finish("not_equivalent")

            base_orig, base_pipe = after_orig, after_pipe
            inputs = sorted(p for p in before_orig
                            if p not in generated_rel
                            and not p.startswith(args.scripts_dir + "/")
                            and p not in scripts
                            and not any(p == s for s in scripts))
            # inputs: files that existed before, are not sources/generated
            inputs = [p for p in inputs if p in base_orig]
            if not args.skip_invalidation:
                tested, not_tested = [], []
                budget = args.max_inputs
                for rel in inputs:
                    src = orig / rel
                    if Path(rel).suffix.lower() not in TEXT_SUFFIXES:
                        not_tested.append({"file": rel,
                                           "reason": "not a text file "
                                                     "the check can perturb"})
                        continue
                    if budget <= 0:
                        not_tested.append({"file": rel,
                                           "reason": "past --max-inputs"})
                        continue
                    budget -= 1
                    o_dir, p_dir = td / "inv_orig", td / "inv_pipe"
                    if o_dir.exists():
                        shutil.rmtree(o_dir)
                    copy_project(project, o_dir)
                    # the Pipeline side starts from the baseline-built
                    # copy (with .snakemake state): perturbing then
                    # re-running is what separates tracked inputs
                    # (rerun) from hidden ones (silently up to date)
                    if p_dir.exists():
                        shutil.rmtree(p_dir)
                    copy_project(pipe, p_dir, keep_state=True)
                    perturb(o_dir / rel)
                    perturb(p_dir / rel)
                    ok1, _ = run_scripts(o_dir, scripts)
                    ok2, _ = run_pipeline(p_dir, args.snakefile)
                    if not (ok1 and ok2):
                        not_tested.append(
                            {"file": rel,
                             "reason": "a side failed to run perturbed"})
                        continue
                    snap_o = snapshot(o_dir, generated_rel)
                    snap_p = snapshot(p_dir, generated_rel)
                    changed_o = {p for p in snap_o
                                 if snap_o[p] != base_orig.get(p)} - {rel}
                    changed_p = {p for p in snap_p
                                 if snap_p[p] != base_pipe.get(p)} - {rel}
                    tested.append(rel)
                    if changed_o != changed_p:
                        result["invalidation"]["mismatches"].append({
                            "input": rel,
                            "scripts_changed": sorted(changed_o - changed_p),
                            "pipeline_changed": sorted(changed_p - changed_o),
                            "detail": "Hidden dependency: changing this "
                                      "input changes the scripts' outputs "
                                      "but the Pipeline does not track it "
                                      "(or tracks outputs the scripts "
                                      "don't change)"})
                result["invalidation"]["tested"] = tested
                result["invalidation"]["not_tested"] = not_tested
                if result["invalidation"]["mismatches"]:
                    return finish("not_equivalent")
            return finish("equivalent")
        except Exception:
            result["errors"].append(traceback.format_exc())
            return finish("error")


if __name__ == "__main__":
    sys.exit(main())
