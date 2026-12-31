# SolidWorks Copilot

> Version 4.3.0 · MIT License · Windows + SOLIDWORKS 2023 COM

A declarative CAD automation and trustworthy-delivery toolkit for mechanical engineers. The design goal is **explicit evidence levels and explicit failure codes**, not "claiming everything works": `verified` requires real-machine evidence; anything unsupported fails closed with a clear code and an alternative path.

[中文文档](README.md) · [Install & Quick Start](#install--quick-start) · [Architecture](#architecture) · [Honest Boundaries](#capability-boundaries--honest-disclosure) · [Evidence & Reproduction](docs/EVIDENCE.md) · [Changelog](CHANGELOG.md)

---

## Install & Quick Start

### 1. Install (editable install from source tree)

Python 3.11+ is required. Native `.SLDPRT` modeling additionally requires Windows + SOLIDWORKS 2023 with COM available.

```bash
git clone https://github.com/lianglk863/solidworks-copilot.git
cd solidworks-copilot
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e ".[cad,dev]"
```

Runtime data (`capabilities.yaml`, `knowledge/kb.json`, `rules/`, `standards/`) is resolved from the source tree. **Use editable install (`pip install -e .`) only**; a plain wheel is not guaranteed to include those data files.

Dependency bounds (verified empirically; do not remove the upper bounds):
- `build123d>=0.13,<0.14` and `cadquery-ocp>=7.9,<8.1`: build123d 0.15 binds nanocct and is incompatible with OCP 8.x, causing 50 test failures.
- The full offline suite imports OCP / build123d at module top level in several test files: `pip install -e ".[dev]"` includes those geometry dependencies; `pip install -e ".[cad,dev]"` is the recommended command.
- The GPU contract test requires `pip install -e ".[gpu]"` (torch); without torch it is explicitly skipped via `pytest.importorskip`.

Optional external runtimes (each fails closed when absent):
- SOLIDWORKS 2023 COM (native feature tree, assembly STEP merge)
- FreeCAD 1.1 headless (`FREECAD_HOME`, parametric tree / TechDraw)
- ODA File Converter (DWG editing; separate license acceptance required)
- CalculiX `ccx` (GPLv2, subprocess isolation only; legal review before commercial use)
- Local ollama `qwen2.5vl:3b` (advisory visual review only, never auto-release)

Environment variable reference: [`.env.example`](.env.example).

### 2. Environment doctor

```bash
swcopilot-doctor          # or: python cli.py doctor
```

Reports core dependencies, optional CAD dependencies, SolidWorks revision, ODA/CalculiX/FreeCAD status, and capability-matrix consistency. Exit code 1 when core dependencies are missing.

### 2.1 Cross-platform portable suite (macOS / Linux / Windows)

`python -m pytest -q` is the **full** offline regression and **requires FreeCAD 1.1 headless** (8 test files hard-import `FreeCAD/Part/Sketcher/Spreadsheet/TechDraw`). On macOS or a clean Linux host it fails with `FREECAD_RUNTIME_MISSING` in those files; run the portable subset instead:

```bash
python -m cli portable-suite --info   # print the ignore list and STEP backend diagnosis
swcopilot portable-suite              # identical to CI (single source: cli.py::PORTABLE_IGNORE)
```

macOS prerequisites (matching GitHub Actions `macos-latest`):

1. **Apple Silicon + macOS 14+**: `simplecadapi==2.3.0.post1` and `torch==2.14.1` publish macOS wheels only for `macosx_14_0_arm64` (Python 3.10–3.13). Intel Macs and macOS <14 have no prebuilt wheel; source builds typically fail.
2. **Upper bounds**: keep `build123d>=0.13,<0.14` / `cadquery-ocp>=7.9,<8.1` from the install command; otherwise build123d 0.15 + OCP 8.x causes 50 failures.
3. **SimpleCADAPI isolated venv** (STEP re-verification backend; must not be mixed with the main OCP environment):

```bash
python -m venv .venv_scapi
.venv_scapi/bin/python -m pip install "simplecadapi==2.3.0.post1"
export SWCOPILOT_STEP_PYTHON="$(pwd)/.venv_scapi/bin/python"
swcopilot portable-suite
```

Without `SWCOPILOT_STEP_PYTHON`, the command still runs but STEP re-verification cases fail closed; check `--info` first. To run the 8 FreeCAD-dependent files on macOS, install FreeCAD 1.1 and set `FREECAD_HOME` / `FREECAD_PYTHON`.

### 3. Run an offline end-to-end example

```bash
python examples/quickstart.py --mock
```

Demonstrates capability lookup, 12-op DXF editing, measured-sample gate, deterministic template plan, and multi-tenant RBAC + hash-chain audit without SolidWorks. With SolidWorks online:

```bash
python examples/quickstart.py --sw --out _quickstart_out
```

### 4. Panel / MCP server

```bash
swcopilot panel --mock    # local panel preview without SW; drop --mock for live SW
swcopilot mcp             # MCP stdio server
swcopilot selftest        # read-only live-machine self-test
```

---

## Architecture

```
Requirement / declarative plan
      │
      ├─ pipeline/sw_build.py            → SW2023 COM native .SLDPRT (14 feature ops)
      │     └─ pipeline/b123d_to_sw.py   → same plan → build123d → STEP, dual-backend compare
      ├─ pipeline/sw_export.py           → STEP/IGES/STL (.SLDASM STEP via sw_assembly_step merge)
      ├─ pipeline/drawing_edit.py        → DXF 12 whitelisted ops (protected layer/entity enforcement)
      │     └─ pipeline/dwg_edit.py      → DWG via ODA Converter, fail-closed when missing
      ├─ pipeline/gen_planner.py         → 4 deterministic templates + optional LLM + human release evidence
      ├─ pipeline/measured_samples.py    → ≥30 sample gate, Cp/Cpk/Ppk
      ├─ pipeline/enterprise.py          → SQLite multi-tenant RBAC + hash-chain audit
      └─ pipeline/plm_adapter.py         → LocalVault + REST backend skeleton
                    │
       4-stage gate gated_pipeline.py · 5-role review role_review.py · drawing_check.py
       License gate sw_license_gate.py · capabilities.yaml/json · knowledge/provenance.py
```

| Path | Purpose |
|---|---|
| `pipeline/` | Core automation modules and gates (57 registered tools) |
| `capabilities.yaml` / `.json` | Capability matrix (YAML source, JSON mirror via `python capabilities.py export`) |
| `knowledge/` | 83 standards/process entries with content hashes and human-review status |
| `benchmarks/` | Tolerance-chain, hit-rate, and calibration benchmarks |
| `tests/` | Offline deterministic tests and contract checks (302 collected; clean env 279 passed / 23 skipped / 0 failed) |
| `docs/` | Architecture, evidence index, license audit, topic guides |
| `examples/` | Quickstart script and archived grain-silo customer pipeline |
| `archive/` | One-off scripts and historical verification reports (not the entry point) |

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Capability Boundaries & Honest Disclosure

- Capability matrix v4.3.0: **87 entries** (verified 63 / stable 22 / pilot 0 / blocked 2), 57 tools.
- Permanently `blocked`: `addin.licensed_modules` (commercial solvers require vendor licensing), `drawing.dimxpert_center_symbols` (center marks / DimXpert auto-annotation).
- Unclosed external dependencies: ≥30 measured silo-shell height samples (default channel intentionally empty); 83 knowledge entries awaiting named human review; ODA Converter for DWG; PLM endpoint/token for REST adapter.
- Live-machine evidence is recorded on SOLIDWORKS 2023 SP1.0 (COM 31.1.0) only; claims do not transfer across versions.
- `Tool success != Task success` — honest boundaries and fail-closed behavior are deliberate design choices.

---

## Evidence & Reproduction

- Evidence index and reproduction commands: [docs/EVIDENCE.md](docs/EVIDENCE.md)
- Full offline regression: `python -m pytest -q` (302 collected; clean env 279 passed / 23 skipped / 0 failed)
- Cross-platform CI: `Tier1 cross-platform headless gate` (6 portable checks on each of ubuntu / windows / macos, all green)
- Capability contract: `python capabilities.py check`

---

## License & Commercial Compliance

The project is MIT ([LICENSE](LICENSE)). Third-party dependency, model-weight, and commercial-host restrictions are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [docs/LICENSE_AUDIT.md](docs/LICENSE_AUDIT.md). `pipeline/sw_license_gate.py` fails closed on CC-BY-NC weights, commercial CAD plugins/hosts, and AGPL dependencies. Automated checks do not replace legal review before commercial deployment.

---

## Contributing

Issue reports with real-environment reproduction steps and incorrect capability-level labels are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [.github/ISSUE_TEMPLATE/](.github/ISSUE_TEMPLATE/).

Version-by-version history: [CHANGELOG.md](CHANGELOG.md); earlier detailed reports: [archive/README_v42_detail.md](archive/README_v42_detail.md) and `archive/reports/`. The ten external review findings and their disposition: [docs/GAP_REGISTER.md](docs/GAP_REGISTER.md).
