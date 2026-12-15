"""Request handling shared by the local server and the in-browser (Pyodide) page.

This module imports nothing beyond the analyzer, so it runs anywhere Python does,
including in a browser on GitHub Pages.
"""

from __future__ import annotations

from .analyze import analyze


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Api:
    """Request handling without sockets, so it can be tested directly.

    ``claude`` turns on the /api/claude endpoint. ``client`` is an Anthropic
    client (or a stand-in for tests); one is created on first use if omitted.
    """

    def __init__(self, claude: bool = False, client=None):
        self.claude = claude
        self._client = client

    def config(self) -> dict:
        from .llm import DEFAULT_MODEL
        return {"claude": self.claude, "model": DEFAULT_MODEL if self.claude else None}

    def handle(self, path: str, data: dict) -> dict:
        message = str(data.get("message", ""))[:10_000]
        context = str(data.get("context", ""))[:20_000]
        setting, shared = data.get("setting", "remote"), data.get("shared", "medium")
        if path == "/api/claude":
            return self._claude(message, context, setting, data)
        if path == "/api/logic":
            return self._logic(message, context, setting, data)
        report = analyze(message, setting, shared, context)
        if path == "/api/analyze":
            return report.to_dict()
        if path == "/api/clarify":
            answers = {str(k): str(v) for k, v in dict(data.get("answers", {})).items()}
            clarified = report.clarify(answers)
            after = analyze(clarified, report.setting, report.shared, report.context)
            return {"clarified": clarified, "before": report.clarity, "after": after.clarity}
        raise ApiError(404, "not found")

    def _logic(self, message: str, context: str, setting: str, data: dict) -> dict:
        """Read the message as an argument and check every conclusion.

        ``argument`` re-checks an edited reading (a corrected formula, a doubted
        premise, a granted assumption) instead of reading the message again.
        ``conclude`` says which clause is the conclusion. ``lean: false`` skips Lean.
        """
        import sys

        from .logic import FormulaError, argument_from_dict, check, run_lean
        try:
            if isinstance(data.get("argument"), dict):
                arg = argument_from_dict(data["argument"])
            elif not message.strip():
                raise ApiError(400, "no message given")
            elif data.get("claude"):
                from .llm import extract_argument_with_claude
                arg = self._call_claude(extract_argument_with_claude, message, context, setting, data)
            else:
                from .argument import extract
                which = data.get("conclude")
                arg = extract(message, conclude=which if isinstance(which, int) else None)
            report = check(arg)
        except FormulaError as e:
            raise ApiError(422, str(e)) from e
        if sys.platform != "emscripten" and report.checks and data.get("lean", True):  # no Lean inside a browser
            report.lean_result = run_lean(report.lean)
        return report.to_dict()

    def _claude(self, message: str, context: str, setting: str, data: dict) -> dict:
        from .llm import analyze_with_claude
        return self._call_claude(analyze_with_claude, message, context, setting, data)

    def _call_claude(self, fn, message: str, context: str, setting: str, data: dict):
        if not self.claude:
            raise ApiError(403, "Claude is off. Restart with `unsaid serve --claude` to turn it on.")
        if not message.strip():
            raise ApiError(400, "no message given")
        from .llm import ClaudeError
        try:
            if self._client is None:
                import anthropic
                self._client = anthropic.Anthropic()
            return fn(message, str(data.get("background", ""))[:500], setting,
                      context, client=self._client, spoken=bool(data.get("spoken")))
        except ImportError as e:
            raise ApiError(501, "Install the optional dependency: pip install 'unsaid[llm]'") from e
        except ClaudeError as e:
            raise ApiError(502, str(e)) from e
        except Exception as e:  # auth, network or rate-limit errors from the SDK
            raise ApiError(502, f"The Claude request failed: {e}") from e
