# Development environment and MCP tools

This policy uses maintained Python releases, current development tools, and
the official MCP SDK. It distinguishes the newest stable interpreter from
prerelease builds and keeps MCP optional for API-only installations.

## Python baseline

Checked against the official Python release page on 2026-11-30:

- Python 3.15.2 is the latest stable patch release.
- Python 3.15 is in bug-fix support.
- Python 3.10 reached end of life on 2026-10-01.
- Python 3.11 is the minimum supported version because the official MCP Python
  SDK requires Python 3.11 or newer.

CI tests Python 3.11, 3.12, 3.13, 3.14, and 3.15. The last verified patch
versions (2026-11-30) are 3.11.18, 3.12.16, 3.13.18, 3.14.10, and 3.15.2.
The 3.15 entry resolves to the latest available patch. Prerelease interpreters
are not production baselines.

## Developer setup

The current uv stable release checked on 2026-11-30 is 0.13.10. The locked
CI toolchain also verifies MCP SDK 2.3.0, Ruff 0.17.6, pytest 9.2.0,
jsonschema 4.26.0, and pip-audit 2.10.1. Install uv from
its official distribution channel and verify the artifact according to upstream
instructions. Do not pipe an unverified remote installer directly into a privileged shell.

From the repository root:

~~~bash
uv python install 3.15
uv sync --locked --all-extras
~~~

The committed uv.lock pins the complete dependency graph, including the dev,
MCP, and tooling extras. Use --locked so the environment fails closed if the
project metadata and lockfile drift apart. Update the lock deliberately with
uv lock, review the diff, and commit it with the pyproject change.

## Quality and security checks

~~~bash
python -m compileall -q src scripts
python scripts/check_development_environment.py --require-mcp --full-toolchain
python -m pytest -q
ruff check .
ruff format --check src/model_council/evaluation/artifact_validation.py src/model_council/mcp_server.py scripts/validate_evaluation_artifacts.py
pip-audit
~~~

CI runs tests across the maintained Python matrix, Ruff lint/format checks,
and a dependency audit. Audit findings must be triaged rather than silently
suppressed.

## MCP SDK and protocol

The integration uses the official Python SDK v2 line (mcp >=2.3,<3), which
implements the 2026-07-28 MCP specification and supports earlier protocol
clients. New integrations use MCPServer and Client, not the v1 FastMCP import.

Install the optional integration:

~~~bash
uv sync --locked --extra mcp --extra tooling
~~~

Run the local stdio server:

~~~bash
uv run --locked --extra mcp --extra tooling python -m model_council.mcp_server
~~~

For a generic MCP host or desktop application that supports stdio, configure:
- command: uv
- arguments: run, --locked, --extra, mcp, --extra, tooling, python, -m, model_council.mcp_server
- working directory: the absolute path to this repository
- transport: stdio

The host launches the process locally; no HTTP endpoint or credentials are
needed for this read-only validator. The exact configuration-file shape varies
between MCP hosts, so map these command, arguments, working-directory, and
transport fields into that host's schema.

NEXUS Core's current `main` branch contains a generic
`ExternalMCPClient` plus a dedicated adapter for the `mcp-hub` catalog
service. That dedicated adapter has an explicit allowlist for the catalog's
read-only tools; it is not a generic manager for arbitrary indexed MCP servers.
This PR provides a standards-based MODEL-COUNCIL stdio server. A direct
NEXUS Core connection would require an explicitly configured
`ExternalServerConfig`, a reviewed tool allowlist, and a cross-repository
integration test. None of those steps is claimed as complete here; this PR
does not modify NEXUS Core or claim a live Hub connection.

The server exposes two read-only tools:

- validate_task_pack: validate a task-pack JSON document supplied in the call.
- validate_run_pair: validate two blinded run records and optional task-pack linkage.

The server accepts JSON payloads, not filesystem paths. It does not read
arbitrary files, invoke shell commands, access credentials, make network
requests, execute model outputs, or run benchmark tasks. This is a narrow
first integration, not an unrestricted MCP bridge or an external MCP Hub
connection. A host application or MCP Hub must be configured separately to launch this local stdio process.

Use MCP Inspector only against a local development instance and inspect tool
schemas before connecting it to a host. Remote HTTP deployment, OAuth, tenant
isolation, rate limiting, and server-side authorization are not implemented.

## Security boundaries and remaining gates

- JSON Schema validation does not encrypt sealed packs or enforce storage access.
  Private and sealed prompts, answers, and graders stay outside this public repo.
- The validator checks recorded budgets and policy equality; it does not enforce
  CPU, memory, network, filesystem, or wall-clock isolation.
- Different system fingerprints do not prove system independence.
- A valid artifact is not a benchmark pass or a superiority claim.
- The human coordinator retains control of unblinding and final decisions.


## Android Termux notes

Termux uses Android's Bionic environment, which does not have the same wheel
availability as standard glibc Linux. Do not force uv-managed CPython or compile
large native tools on-device just to match the CI image.

The official Termux package recipe currently targets CPython 3.14.10; the
upstream CPython 3.15.2 release is not yet the Termux package baseline. Do not
install the generic Android embeddable archive into Termux or force a source
build merely to match CI. Update the native Termux package and confirm its
version first. Python 3.11+ is supported by this project and its MCP SDK, while
Linux CI separately verifies CPython 3.15.2.

Install the runtime and MCP extras without the optional desktop tooling group:

~~~bash
pkg update && pkg upgrade
pkg install python git
python --version
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --only-binary=:all: -e ".[mcp]"
python scripts/check_development_environment.py --require-mcp
python scripts/check_termux_environment.py
~~~

The Termux commands use an isolated virtual environment and binary-only
third-party installs by default, avoiding surprise native compilation on the
phone. If pip cannot find a compatible binary wheel (especially for
pydantic-core), stop there and retain the error; do not remove the binary-only
guard or launch an unbounded source build. That result means this Termux
interpreter/platform combination is not yet certified for the MCP runtime.

The Termux diagnostic checks the active Android interpreter, required package
versions, pip consistency, and launches the MCP server as a real STDIO child
process. It fails closed if the two expected tools cannot be listed and called.
Run it on the device after installation and retain its JSON output as device
acceptance evidence. It has not been run on a physical device by this PR.

The full uv/Ruff/pip-audit toolchain remains mandatory in Linux CI. The general
checker allows those optional developer tools to be absent on Termux unless
--full-toolchain is explicitly requested.
