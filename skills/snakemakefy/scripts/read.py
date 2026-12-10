"""Flow scan for snakemakefy: read a Script Sequence without running it.

For each `.py` file, and for each `.ipynb` (Python kernel only: its code
cells are tangled, in order, into a .py under --tangled-dir), report:

- files read / written (string-literal paths through open()/Path/pandas
  idioms, as far as they are literals);
- findings a naive conversion would get wrong: `reassigned` (assigned,
  used, assigned again across the Sequence), `in_place_file` (a literal
  path read then written), `loop` (top-level for/while), `global_side_effect`
  (os.chdir, os.environ writes, sys.path edits), `display_line` counts,
  `unresolved_name` (loaded, never assigned/imported/defined),
  `already_snakemake`, `unsupported_kernel`.

Writes JSON to --out. Exit 0 unless a script file is missing or a
notebook cannot be parsed (reported in the JSON's `errors`).
"""
import argparse
import ast
import builtins
import json
import re
import sys
from pathlib import Path

BUILTINS = set(dir(builtins))
READ_FUNCS = {"open", "read_csv", "read_table", "read_excel", "read_json",
              "read_text", "loadtxt", "genfromtxt"}
WRITE_FUNCS = {"to_csv", "to_excel", "to_json", "write_text", "savetxt",
               "dump", "dumps"}
SNAKEMAKE_RE = re.compile(r"(?m)^\s*rule\s+\w+\s*:|^\s*checkpoint\s+\w+\s*:"
                          r"|\bfrom\s+snakemake\b|\bimport\s+snakemake\b")


def tangle_notebook(path: Path, tangled_dir: Path):
    """(tangled_path|None, kernel_notebook_info, errors)."""
    try:
        nb = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return None, {}, [f"{path.name}: cannot parse notebook JSON: {e}"]
    kernel = (nb.get("metadata") or {}).get("kernelspec") or {}
    lang = (kernel.get("language") or kernel.get("name") or "").lower()
    info = {"kernel": kernel}
    if lang and "python" not in lang:
        info["unsupported_kernel"] = lang
        return None, info, []
    parts, skipped = [], []
    for i, cell in enumerate(nb.get("cells") or []):
        src = "".join(cell.get("source") or [])
        if cell.get("cell_type") != "code":
            continue
        if src.lstrip().startswith("%%"):
            skipped.append({"cell": i, "first_line": src.splitlines()[0][:60]})
            continue
        parts.append(f"# %% cell {i}\n{src}")
    tangled_dir.mkdir(parents=True, exist_ok=True)
    out = tangled_dir / f"{path.stem}.py"
    out.write_text("\n".join(parts), encoding="utf-8")
    info["skipped_cells"] = skipped
    return out, info, []


def literal_str(node):
    return node.value if isinstance(node, ast.Constant) and \
        isinstance(node.value, str) else None


def call_name(node):
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def analyze_tree(tree, seq_index):
    """Per-file facts. seq_index is the file's position in the Sequence."""
    reads, writes, findings = [], [], []
    defined, loaded = set(), {}   # name -> first load line
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                defined.add((a.asname or a.name).split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                defined.add(a.asname or a.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            defined.add(node.name)
            for a in (getattr(node, "args", None).args if hasattr(node, "args") else []):
                defined.add(a.arg)
            if hasattr(node, "args"):
                for a in list(node.args.kwonlyargs):
                    defined.add(a.arg)
                if node.args.vararg:
                    defined.add(node.args.vararg.arg)
                if node.args.kwarg:
                    defined.add(node.args.kwarg.arg)
        elif isinstance(node, ast.arg):
            defined.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            loaded.setdefault(node.id, getattr(node, "lineno", None))
        if isinstance(node, ast.comprehension):
            for n in ast.walk(node.target):
                if isinstance(n, ast.Name):
                    defined.add(n.id)
        if isinstance(node, ast.Call):
            name = call_name(node)
            mode = None
            if name == "open" and len(node.args) > 1:
                mode = literal_str(node.args[1])
            path = None
            if node.args:
                path = literal_str(node.args[0])
            if name in READ_FUNCS and path:
                reads.append({"path": path, "line": node.lineno})
            elif name == "Path" and path:
                reads.append({"path": path, "line": node.lineno})
            if name in WRITE_FUNCS and path:
                writes.append({"path": path, "line": node.lineno})
            if mode in ("w", "a", "x", "w+", "a+") and path:
                writes.append({"path": path, "line": node.lineno})
            if name == "read_text" and path:
                reads.append({"path": path, "line": node.lineno})
            # method-style: Path(x).write_text(...)
            if isinstance(node.func, ast.Attribute) and node.func.attr in (
                    "read_text", "read_bytes"):
                inner = node.func.value
                if isinstance(inner, ast.Call) and call_name(inner) == "Path" \
                        and inner.args:
                    p = literal_str(inner.args[0])
                    if p:
                        reads.append({"path": p, "line": node.lineno})
            if isinstance(node.func, ast.Attribute) and node.func.attr in (
                    "write_text", "write_bytes"):
                inner = node.func.value
                if isinstance(inner, ast.Call) and call_name(inner) == "Path" \
                        and inner.args:
                    p = literal_str(inner.args[0])
                    if p:
                        writes.append({"path": p, "line": node.lineno})
    # top-level structure findings (module body only)
    for stmt in getattr(tree, "body", []):
        if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
            findings.append({"type": "loop", "line": stmt.lineno,
                             "kind": type(stmt).__name__})
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call) \
                and call_name(stmt.value) == "print":
            findings.append({"type": "display_line", "line": stmt.lineno,
                             "kind": "print"})
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Name):
            findings.append({"type": "display_line", "line": stmt.lineno,
                             "kind": "bare_name", "name": stmt.value.id})
    # global side effects anywhere at module level source scan (AST walk)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            val = node.func.value
            base = val.id if isinstance(val, ast.Name) else None
            if base == "os" and attr == "chdir":
                findings.append({"type": "global_side_effect",
                                 "line": node.lineno, "kind": "os.chdir"})
            if base == "sys" and attr in ("append", "insert") \
                    and getattr(val, "attr", None) is None:
                findings.append({"type": "global_side_effect",
                                 "line": node.lineno, "kind": "sys.path edit"})
        if isinstance(node, ast.Attribute) and node.attr == "path" \
                and isinstance(node.value, ast.Name) and node.value.id == "sys":
            findings.append({"type": "global_side_effect",
                             "line": getattr(node, "lineno", None),
                             "kind": "sys.path edit"})
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for tgt in node.targets:
                if isinstance(tgt, ast.Subscript) \
                        and isinstance(tgt.value, ast.Attribute) \
                        and tgt.value.attr == "environ":
                    findings.append({"type": "global_side_effect",
                                     "line": node.lineno,
                                     "kind": "os.environ write"})
    return {"reads": reads, "writes": writes, "findings": findings,
            "defined": defined, "loaded": loaded}


def reassigned_in_file(tree):
    """Names assigned, loaded, then assigned again (module level, in order)."""
    assigned, loaded_since, out = set(), set(), []
    for stmt in getattr(tree, "body", []):
        loads = {n.id for n in ast.walk(stmt)
                 if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        stores = {n.id for n in ast.walk(stmt)
                  if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        for name in sorted(stores):
            if name in loaded_since:
                out.append({"type": "reassigned", "name": name,
                            "line": stmt.lineno})
        loaded_since |= loads
        assigned |= stores
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", required=True)
    ap.add_argument("--scripts", required=True,
                    help="comma-separated, in run order")
    ap.add_argument("--tangled-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    project = Path(args.project)
    tangled_dir = Path(args.tangled_dir)
    scripts = [s.strip() for s in args.scripts.split(",") if s.strip()]
    result = {"project": str(project), "scripts": [], "findings": [],
              "unresolved_names": [], "errors": []}
    per_file_defined, all_loaded = set(), {}
    read_paths, write_paths = {}, {}

    for si, rel in enumerate(scripts):
        path = project / rel
        entry = {"path": rel, "index": si}
        if not path.exists():
            result["errors"].append(f"{rel}: not found in {project}")
            result["scripts"].append(entry)
            continue
        source_text = path.read_text(encoding="utf-8", errors="replace")
        if SNAKEMAKE_RE.search(source_text):
            entry["already_snakemake"] = True
            result["findings"].append({"type": "already_snakemake",
                                       "script": rel})
        tangled = None
        if path.suffix == ".ipynb":
            tangled, info, errs = tangle_notebook(path, tangled_dir)
            result["errors"].extend(errs)
            entry["notebook"] = info
            if info.get("unsupported_kernel"):
                entry["unsupported_kernel"] = info["unsupported_kernel"]
                result["findings"].append(
                    {"type": "unsupported_kernel", "script": rel,
                     "kernel": info["unsupported_kernel"]})
                result["scripts"].append(entry)
                continue
            if tangled is None:
                result["scripts"].append(entry)
                continue
            entry["tangled"] = str(tangled)
            code_path = tangled
        else:
            code_path = path
        try:
            tree = ast.parse(code_path.read_text(encoding="utf-8"),
                             filename=str(code_path))
        except SyntaxError as e:
            result["errors"].append(f"{rel}: syntax error: {e}")
            result["scripts"].append(entry)
            continue
        facts = analyze_tree(tree, si)
        entry["files_read"] = facts["reads"]
        entry["files_written"] = facts["writes"]
        entry["findings"] = facts["findings"] + reassigned_in_file(tree) + [
            {"type": "in_place_file", "path": p}
            for p in sorted({r["path"] for r in facts["reads"]}
                            & {w["path"] for w in facts["writes"]})]
        result["findings"].extend(
            {**f, "script": rel} for f in entry["findings"]
            if f["type"] != "display_line")
        if any(f["type"] == "display_line" for f in entry["findings"]):
            result["findings"].append(
                {"type": "display_lines", "script": rel,
                 "count": sum(1 for f in entry["findings"]
                              if f["type"] == "display_line")})
        per_file_defined |= facts["defined"]
        for name, line in facts["loaded"].items():
            all_loaded.setdefault(name, {"script": rel, "line": line})
        for r in facts["reads"]:
            read_paths.setdefault(r["path"], si)
        for w in facts["writes"]:
            write_paths.setdefault(w["path"], si)
        result["scripts"].append(entry)

    # sequence-level: handoff files + in-place across scripts
    for p in sorted(set(read_paths) & set(write_paths)):
        if write_paths[p] < read_paths[p]:
            result["findings"].append(
                {"type": "handoff_file", "path": p,
                 "written_by": write_paths[p], "read_by": read_paths[p]})
        elif read_paths[p] < write_paths[p]:
            result["findings"].append(
                {"type": "in_place_file", "path": p,
                 "read_by": read_paths[p], "written_by": write_paths[p]})

    result["unresolved_names"] = sorted(
        name for name in all_loaded
        if name not in per_file_defined and name not in BUILTINS)
    for name in result["unresolved_names"]:
        result["findings"].append({"type": "unresolved_name", "name": name,
                                   **all_loaded[name]})
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"{out}: {len(result['findings'])} findings, "
          f"{len(result['unresolved_names'])} unresolved names")
    return 0


if __name__ == "__main__":
    sys.exit(main())
