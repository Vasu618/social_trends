"""Build only the static public frontend for Vercel Drop."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent.parent


def package(origin):
    url = urlsplit(origin)
    if (
        not url.hostname
        or url.scheme != "https"
        or url.port not in (None, 443)
        or origin.rstrip("/") != "https://" + url.hostname
        or not all(c.isalnum() or c in "-." for c in url.hostname)
    ):
        raise ValueError("Supply only the public HTTPS API origin without credentials or a path")
    origin = origin.rstrip("/")
    target = ROOT / ".state" / "dashboard.zip"
    target.parent.mkdir(exist_ok=True)
    with TemporaryDirectory() as out:
        subprocess.run(
            ["npm", "run", "build", "--", "--outDir", out, "--emptyOutDir"],
            cwd=ROOT / "web",
            env={**os.environ, "VITE_API_URL": origin},
            check=True,
        )
        dist = Path(out)
        assets = sorted((dist / "assets").iterdir())
        if not any(
            a.suffix == ".js" and origin.encode() in a.read_bytes() for a in assets
        ):
            raise ValueError("API origin missing from built dashboard")
        with ZipFile(target.with_suffix(".tmp"), "w", ZIP_DEFLATED) as bundle:
            bundle.write(dist / "index.html", "index.html")
            for a in assets:
                if a.is_symlink() or a.suffix not in {".css", ".js", ".woff2"}:
                    raise ValueError(f"Unexpected asset: {a.name}")
                bundle.write(a, a.relative_to(dist).as_posix())
        target.with_suffix(".tmp").replace(target)
    return target


if __name__ == "__main__":
    print(package(os.environ["VITE_API_URL"]))
