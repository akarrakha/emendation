#!/usr/bin/env python3
"""Extract and SHA-256 verify libInfraFtpClient.so and libInfraCertificate.so
from an official Sony Update_ILCE7CV203.exe package (no Sony binaries are bundled)."""
import argparse
import hashlib
import importlib.util
import io
import pathlib
import shutil
import subprocess
import sys
import tempfile

EXPECTED_EXE = "e382c3deecb8d0fe8463a2451ddbfa897cd131a1797170d05936fabc4ffaf6f8"
EXPECTED_LIBS = {
    "libInfraFtpClient.so": "2b5de6ce967d69564e9ee064f83a34e4f820cd42b8a09ae0e90ee20888e29a09",
    "libInfraCertificate.so": "793c410bde5b406eb339f0a6c006029750b6dc01e270485c920ee391688a5fbd",
}


def extract_cab(cab: pathlib.Path, out_dir: pathlib.Path) -> pathlib.Path:
    if shutil.which("expand.exe"):
        subprocess.run(["expand.exe", str(cab), "-F:*.dat", str(out_dir)], check=True)
    elif shutil.which("cabextract"):
        subprocess.run(["cabextract", "-F", "*.dat", "-d", str(out_dir), str(cab)], check=True)
    else:
        raise SystemExit("Need Windows expand.exe or cabextract to unpack the firmware CAB")
    matches = list(out_dir.glob("*.dat"))
    if not matches:
        raise SystemExit("Firmware .dat payload not found inside CAB")
    return matches[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("exe", type=pathlib.Path, help="Path to official Sony Update_ILCE7CV203.exe")
    ap.add_argument("--out", type=pathlib.Path, required=True, help="Output directory for verified .so files")
    default_fwtool_dir = pathlib.Path(__file__).resolve().parent / "fwtool.py"
    ap.add_argument(
        "--fwtool-dir",
        type=pathlib.Path,
        default=default_fwtool_dir,
        help="Directory containing fwtool.py (default: <script_dir>/fwtool.py)",
    )
    args = ap.parse_args()

    fwtool_py = args.fwtool_dir / "fwtool.py"
    if not fwtool_py.is_file():
        raise SystemExit(f"fwtool.py not found in {args.fwtool_dir}")

    raw = args.exe.read_bytes()
    exe_sha = hashlib.sha256(raw).hexdigest()
    if exe_sha != EXPECTED_EXE:
        raise SystemExit(f"Unexpected Update_ILCE7CV203.exe SHA-256: {exe_sha}")

    sig = bytes(b ^ 0xFF for b in b"MSCF\x00\x00\x00\x00")
    off = raw.find(sig)
    if off < 0:
        raise SystemExit("XOR-obfuscated CAB signature not found")

    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        td_p = pathlib.Path(td)
        cab = td_p / "firmware.cab"
        cab.write_bytes(raw[off:].translate(bytes(range(255, -1, -1))))
        dat = extract_cab(cab, td_p)

        sys.path.insert(0, str(args.fwtool_dir))
        spec = importlib.util.spec_from_file_location("fwtool_cli", fwtool_py)
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)

        found = {}

        def walk(files):
            for item in files:
                if item.contents is None:
                    continue
                name = pathlib.PurePosixPath(item.path).name
                if name in EXPECTED_LIBS:
                    data = item.contents.read()
                    digest = hashlib.sha256(data).hexdigest()
                    if digest != EXPECTED_LIBS[name]:
                        raise RuntimeError(f"SHA-256 mismatch for {name}: {digest}")
                    (args.out / name).write_bytes(data)
                    found[name] = (len(data), digest)
                elif name == "nflasha15" or item.path.endswith(".tar"):
                    sub = io.BytesIO(item.contents.read())
                    if cli.archive.isArchive(sub):
                        sub.seek(0)
                        walk(cli.archive.readArchive(sub))

        cli.writeFileTree = lambda files, path: walk(files)
        with dat.open("rb") as f:
            cli.unpackCommand(f, str(td_p / "fw_tmp"))

    for name in EXPECTED_LIBS:
        if name not in found:
            raise SystemExit(f"Missing extracted library: {name}")
        size, digest = found[name]
        print(f"OK  {name:24s} {size:8d} B  sha256={digest}")


if __name__ == "__main__":
    main()
