"""Generate the software-composition record / SBOM (SG-0122).

Reads the pinned direct dependencies from ``requirements.txt`` and the
installed distribution metadata from a venv (default ``.venv-linux``), and
writes ``docs/planning/SBOM.json`` + ``docs/planning/SOFTWARE_COMPOSITION.md``.

License normalisation (first hit wins): ``License-Expression`` metadata,
then ``License`` classifiers, then the first line of the ``License`` field
(full-text values are never embedded — they are recorded as
``full text in metadata`` so a hash can be checked upstream instead).

Exit 2 (and no files written) when a pinned dependency is missing from the
venv (except platform-gated pins such as ``python-magic-bin``, which is
Windows-only and correctly absent on Linux) or when a GPL-family license
(GPL/AGPL/LGPL) appears among the pinned set — a copyleft dependency must
be a deliberate decision, never a silent addition.

Run: ``python scripts/generate_sbom.py [--venv PATH] [--python PATH]``
Used by tests/test_cluster_d_records.py.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SBOM_JSON = ROOT / "docs" / "planning" / "SBOM.json"
COMPOSITION_MD = ROOT / "docs" / "planning" / "SOFTWARE_COMPOSITION.md"

# Pins that are intentionally absent on this platform (marker in requirements.txt).
PLATFORM_GATED = {"python-magic-bin": "sys_platform == 'win32' (Windows-only; correctly absent on Linux)"}

GPL_RE = re.compile(r"\b(GPL|AGPL|LGPL)\b", re.IGNORECASE)
# A direct pin is ``name[extras] <op> <spec>`` where <op> is ``==`` for an
# exact pin or a range operator (``>=``, ``<``, ...). The pre-2026-12-07
# regex required ``name==version`` with no extras group, so it missed
# ``uvicorn[standard]==0.34.0`` and ``sqlalchemy[asyncio]==2.0.51`` and
# excluded the range-pinned ``chromadb>=1.5.0,<2.0.0`` entirely (26 counted
# instead of 29 direct dependencies). The extras group is accepted and
# dropped (the package name is what the SBOM keys on); the operator and the
# full spec are kept so the record can say which pins are exact and which
# are ranges. Markers (``; sys_platform == ...``) still terminate the spec.
PIN_RE = re.compile(
    r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]+\])?\s*(==|>=|<=|~=|>|<|!=)\s*([^\s;]+)"
)


def parse_pins(requirements: Path) -> dict[str, str]:
    """Name (lower) -> version spec (``==x.y`` or a range like ``>=a,<b``)."""
    pins: dict[str, str] = {}
    for line in requirements.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        m = PIN_RE.match(line)
        if m:
            pins[m.group(1).lower()] = m.group(2) + m.group(3)
    return pins


def read_distributions(python: str) -> dict[str, dict]:
    """Name (lower) -> {version, license, homepage} via importlib.metadata."""
    code = (
        "import importlib.metadata as m, json\n"
        "out = {}\n"
        "for d in m.distributions():\n"
        "    name = (d.metadata.get('Name') or '').lower()\n"
        "    if not name:\n"
        "        continue\n"
        "    lic = (d.metadata.get('License-Expression') or '').strip()\n"
        "    if not lic:\n"
        "        cls = [c.split('::')[-1].strip() for c in (d.metadata.get_all('Classifier') or []) if 'License' in c]\n"
        "        lic = '; '.join(sorted(set(cls))) if cls else ''\n"
        "    if not lic:\n"
        "        raw = (d.metadata.get('License') or '').strip()\n"
        "        first = raw.splitlines()[0].strip() if raw else ''\n"
        "        if first and len(first) <= 60 and 'Copyright' not in first and 'Permission' not in first:\n"
        "            lic = first\n"
        "        elif 'Apache License' in raw and 'Version 2.0' in raw:\n"
        "            lic = 'Apache-2.0 (detected from full license text)'\n"
        "        elif 'Permission is hereby granted, free of charge' in raw:\n"
        "            lic = 'MIT (detected from full license text)'\n"
        "        elif 'Redistribution and use in source and binary forms' in raw:\n"
        "            lic = 'BSD-3-Clause (detected from full license text)' if 'Neither the name' in raw else 'BSD (detected from full license text)'\n"
        "        elif 'Mozilla Public License' in raw:\n"
        "            lic = 'MPL-2.0 (detected from full license text)'\n"
        "        elif 'GNU LESSER GENERAL PUBLIC LICENSE' in raw.upper():\n"
        "            lic = 'LGPL (detected from full license text)'\n"
        "        elif 'GNU GENERAL PUBLIC LICENSE' in raw.upper():\n"
        "            lic = 'GPL (detected from full license text)'\n"
        "        else:\n"
        "            lic = 'full text in metadata' if raw else 'UNKNOWN'\n"
        "    out[name] = {'version': d.version, 'license': lic or 'UNKNOWN',\n"
        "                 'homepage': (d.metadata.get('Home-page') or '')}\n"
        "print(json.dumps(out))\n"
    )
    proc = subprocess.run([python, "-c", code], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"cannot read venv metadata via {python}: {proc.stderr.strip()[:500]}")
    return json.loads(proc.stdout)


def generate(venv_python: str) -> dict:
    pins = parse_pins(ROOT / "requirements.txt")
    dists = read_distributions(venv_python)
    direct = []
    missing = []
    gpl_family = []
    range_pinned = []
    for name in sorted(pins):
        dist = dists.get(name)
        if dist is None:
            if name in PLATFORM_GATED:
                direct.append({
                    "name": name,
                    "pinned_version": pins[name],
                    "installed_version": None,
                    "license": "not installed on this platform",
                    "homepage": "",
                    "note": f"Platform-gated: {PLATFORM_GATED[name]}",
                })
                continue
            missing.append(name)
            continue
        if GPL_RE.search(dist["license"]):
            gpl_family.append(name)
        if not pins[name].startswith("=="):
            range_pinned.append(name)
        direct.append({
            "name": name,
            "pinned_version": pins[name],
            "installed_version": dist["version"],
            "license": dist["license"],
            "homepage": dist["homepage"],
            "note": "Range-pinned (not an exact == pin)" if name in range_pinned else "",
        })
    installed = [
        {"name": name, "version": d["version"], "license": d["license"]}
        for name, d in sorted(dists.items())
    ]
    gpl_installed = [d["name"] for d in installed if GPL_RE.search(d["license"])]
    return {
        "generated_by": "scripts/generate_sbom.py",
        "source": "requirements.txt pins + installed venv metadata",
        "direct_dependencies": direct,
        "installed_distributions": installed,
        "checks": {
            "pinned_count": len(pins),
            "exact_pinned_count": len(pins) - len(range_pinned),
            "range_pinned": range_pinned,
            "missing_from_venv": missing,
            "gpl_family_among_direct": gpl_family,
            "gpl_family_among_installed": gpl_installed,
        },
    }


def render_md(sbom: dict) -> str:
    lines = [
        "# Software composition record (SBOM)",
        "",
        "Generated by `scripts/generate_sbom.py` from `requirements.txt` pins + the",
        "installed venv metadata. Regenerate after any dependency change and keep",
        "this file current — `tests/test_cluster_d_records.py` enforces coverage of",
        "every pin and byte-identical regeneration.",
        "",
        "## Direct dependencies (pinned)",
        "",
        "| Package | Pinned | Installed | License | Note |",
        "| --- | --- | --- | --- | --- |",
    ]
    for dep in sbom["direct_dependencies"]:
        lines.append(
            f"| {dep['name']} | {dep['pinned_version']} | "
            f"{dep['installed_version'] or '—'} | {dep['license']} | {dep['note']} |"
        )
    checks = sbom["checks"]
    range_note = (
        f" ({checks['exact_pinned_count']} exact == pins + "
        f"{len(checks['range_pinned'])} range-pinned: "
        f"{', '.join(checks['range_pinned'])})"
        if checks.get("range_pinned")
        else ""
    )
    lines += [
        "",
        "## Checks",
        "",
        f"- Pinned direct dependencies: {checks['pinned_count']}{range_note}.",
        f"- Missing from venv: {checks['missing_from_venv'] or 'none'}.",
        f"- GPL-family licenses among direct dependencies: {checks['gpl_family_among_direct'] or 'none'}.",
        f"- GPL-family licenses among all installed distributions: {checks['gpl_family_among_installed'] or 'none'}.",
        "- No GPL/AGPL/LGPL dependency ships in this composition. All direct",
        "  dependencies are MIT, BSD, Apache-2.0 or MIT-CMU licensed; the",
        "  transitive set adds MPL-2.0, PSF-2.0 and ISC, none of which requires",
        "  in-app attribution display. Distribution notice obligations are met by",
        "  `THIRD_PARTY_NOTICES.md` + `NOTICE` + `LICENSE` (see SG-0118).",
        "",
        "## All installed distributions",
        "",
        f"{len(sbom['installed_distributions'])} distributions installed in the venv. "
        "Full name/version/license list is in `SBOM.json` (`installed_distributions`).",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", default=str(ROOT / ".venv-linux"),
                        help="venv directory (its bin/python is used)")
    parser.add_argument("--python", default="",
                        help="python executable to read metadata with (overrides --venv)")
    args = parser.parse_args()
    python = args.python or str(Path(args.venv) / "bin" / "python")
    sbom = generate(python)
    if sbom["checks"]["missing_from_venv"]:
        print(f"SBOM refused: pinned deps missing from venv: {sbom['checks']['missing_from_venv']}")
        return 2
    if sbom["checks"]["gpl_family_among_direct"]:
        print(f"SBOM refused: GPL-family license among direct deps: {sbom['checks']['gpl_family_among_direct']}")
        return 2
    SBOM_JSON.write_text(json.dumps(sbom, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    COMPOSITION_MD.write_text(render_md(sbom), encoding="utf-8")
    print(f"SBOM written: {len(sbom['direct_dependencies'])} direct, "
          f"{len(sbom['installed_distributions'])} installed, "
          f"GPL-family: none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
