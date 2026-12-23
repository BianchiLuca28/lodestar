"""Error mode (#259, ADR 0036): when config/ is invalid or the database update fails, the app
still starts, so the page can say what is wrong instead of the container restarting in a loop.
Only /api/health answers, with the problems; every other /api route is refused with 503. No
database, no scheduler, no Telegram. Fixing the file and restarting brings the app back."""

import re
from importlib.metadata import version

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from lodestar.api.health import HealthResponse, StartupProblem

# The loader's lines: "rules.yaml → rules[0].limit: Input should be…" or "plan.md: file missing…"
_LINE = re.compile(r"^(?P<file>[\w.\-]+\.(?:yaml|md|db))(?: → (?P<field>[^:]+))?: (?P<msg>.+)$")


def problems_of(text: str, default_file: str | None = None) -> list[StartupProblem]:
    """One problem per line of the error, with its file and field when the line names them."""
    found = []
    for line in (line.strip() for line in text.splitlines()):
        if not line:
            continue
        match = _LINE.match(line)
        if match:
            found.append(StartupProblem(file=match["file"], field=match["field"],
                                        message=match["msg"]))  # fmt: skip
        elif found:  # a message over several lines (a YAML error shows where it is)
            found[-1].message += f"\n{line}"
        else:
            found.append(StartupProblem(file=default_file, field=None, message=line))
    return found


def error_app(problems: list[StartupProblem]) -> FastAPI:
    app = FastAPI(title="Lodestar (error mode)")
    app.state.startup_problems = problems

    @app.get("/api/health")
    def health() -> HealthResponse:
        return HealthResponse(status="error", version=version("lodestar"), problems=problems)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def refused(rest: str, request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "key": "error.startupFailed",
                "detail": "Lodestar started in error mode: see /api/health",
            },
            status_code=503,
        )

    return app
