"""Re-vendor the front-end bundle into src/snakeboard/www/.

    python tools/vendor_frontend.py --bundle PATH --react DIR

--bundle  the built widget bundle file. In the R board's repository it
          is `inst/htmlwidgets/targetsboard.js`; here it is vendored
          under the name snakeboard.js.
--react   a folder holding react.min.js, react-dom.min.js,
          shim.min.js and react-tools.js (in order: React 18.2.0,
          core-js 2.5.3, and reactR 2.0.0's react-tools.js -- the
          copies the spike used are in any R board library installation's
          www/ and reactR/htmlwidgets/lib/)

Prints the SHA-256 of each copied file: paste the table into
docs/FRONTEND_CONTRACT.md, and bump BUNDLE_VERSION in app.py. Vendoring a
bundle is an interim step (ADR 0006 in the R board's repository);
when both boards need a widget change, the widget becomes an npm package
and this script goes away.
"""
import argparse
import hashlib
import shutil
import sys
from pathlib import Path

WWW = Path(__file__).resolve().parents[1] / "src" / "snakeboard" / "www"
REACT_FILES = ["react.min.js", "react-dom.min.js", "shim.min.js", "react-tools.js"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bundle", required=True,
                   help="path to the built widget bundle (the R board's "
                        "inst/htmlwidgets/targetsboard.js)")
    p.add_argument("--react", required=True, help="folder with the four host scripts")
    args = p.parse_args(argv)

    sources = {name: Path(args.react) / name for name in REACT_FILES}
    bundle = Path(args.bundle)
    sources["snakeboard.js"] = bundle
    license_src = bundle.with_name(bundle.name + ".LICENSE.txt")
    if license_src.exists():
        sources["snakeboard.js.LICENSE.txt"] = license_src
    for name, src in sources.items():
        if not src.exists():
            print(f"missing: {src}", file=sys.stderr)
            return 1

    WWW.mkdir(parents=True, exist_ok=True)
    print("| file | sha256 | bytes |")
    print("|---|---|---|")
    for name, src in sources.items():
        dst = WWW / name
        shutil.copyfile(src, dst)
        print(f"| `{name}` | `{sha256(dst)}` | {dst.stat().st_size} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
