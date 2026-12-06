"""Optional deeper analysis with Claude.

The rule-based detectors catch surface patterns. A language model can catch the
subtle cases ("she knows which model she picked, but would never think to say
it"). This module is optional: it needs `pip install unsaid[llm]` and an
ANTHROPIC_API_KEY in the environment.
"""

from __future__ import annotations

import json
import os

DEFAULT_MODEL = os.environ.get("UNSAID_MODEL", "claude-sonnet-5-5")

PROMPT = """You help people notice the context a speaker knows but did not say.

Speaker/listener background: {background}
Conversation setting: {setting}

Message:
\"\"\"{message}\"\"\"

List the pieces of hidden context the listener would need in order to actually
help. Skip anything the listener could easily infer in this setting. Vagueness
that is harmless here should be left out. Then write at most 3 short, friendly
clarifying questions, the ones that would recover the most missing information,
phrased so a non-technical person could answer them.

Reply with JSON only, in this shape:
{{"gaps": [{{"phrase": "...", "missing": ["..."], "why_it_matters": "..."}}],
 "questions": ["..."]}}"""


def analyze_with_claude(message: str, background: str = "", setting: str = "remote",
                        model: str = DEFAULT_MODEL) -> dict:
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise SystemExit("Install the optional dependency: pip install 'unsaid[llm]'") from e

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=model,
        max_tokens=1024,
        messages=[{"role": "user", "content": PROMPT.format(
            message=message, background=background or "unknown", setting=setting)}],
    )
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    return json.loads(text)
