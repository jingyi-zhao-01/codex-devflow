"""Bundle tracked files, both tested static hooks and their dependency notices."""
import json
from pathlib import Path
import subprocess
import tarfile

target = "x86_64-unknown-linux-musl"
binaries = [Path("native/target") / target / "release" / name for name in ("rolling-hook", "pr-hook")]
version = json.loads(Path("plugins/rolling-slots/.codex-plugin/plugin.json").read_text())["version"]
for binary in binaries:
    if subprocess.check_output([binary, "--version"], text=True).strip() != f"{binary.name} {version}":
        raise SystemExit(f"{binary.name} version mismatch")

metadata = json.loads(subprocess.check_output([
    "cargo", "metadata", "--manifest-path", "native/Cargo.toml", "--locked", "--offline",
    "--filter-platform", target, "--format-version=1",
]))
sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
root = Path("codex-rolling-slots")
licenses = root / "native/licenses"
with tarfile.open(f"codex-rolling-slots-{version}-linux-x86_64.tar.gz", "w:gz") as archive:
    files = subprocess.check_output(["git", "ls-files", "-z", "--", ".", ":(exclude)extensions"], text=True)
    for name in files.split("\0")[:-1]:
        archive.add(name, root / name, recursive=False)
    for binary in binaries:
        archive.add(binary, root / f"native/{binary.name}-linux-x86_64")
    archive.add(sysroot / "share/doc/rust/COPYRIGHT-library.html", licenses / "COPYRIGHT-library.html")
    for pkg in metadata["packages"]:
        if pkg["source"]:
            directory = Path(pkg["manifest_path"]).parent
            for notice in [directory / "LICENSE-MIT", *directory.glob("LICENSE-UNICODE*")]:
                archive.add(notice, licenses / f"{pkg['name']}-{pkg['version']}-{notice.name}")
