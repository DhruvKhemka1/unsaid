"""Optional deeper analysis with Claude.

The rule-based detectors catch surface patterns. A language model can catch the
subtle cases ("she knows which model she picked, but would never think to say
it"). This module is optional: it needs `pip install unsaid[llm]` and Claude
API credentials (`ant auth login`, or ANTHROPIC_API_KEY in the environment).
"""

from __future__ import annotations

import json
import os

DEFAULT_MODEL = os.environ.get("UNSAID_MODEL", "claude-opus-5-5")
DEFAULT_EFFORT = os.environ.get("UNSAID_EFFORT", "medium")

SYSTEM = """You help people notice the context a speaker knows but did not say.

Given a message, list the pieces of hidden context a listener would need in
order to actually help. Skip anything the listener could easily infer in the
given setting or from the earlier conversation: vagueness that is harmless
there should be left out, and a clear message should get an empty list. Then
write at most 3 short, friendly clarifying questions, the ones that would
recover the most missing information, phrased so a non-technical person could
answer them. Rate clarity from 0 (impossible to act on) to 100 (nothing
important missing).

Also write feedback for the speaker: one or two warm sentences saying what a
listener would need from them, with no lecturing. Then write a suggested
rewrite of the message that keeps the speaker's words and voice but marks each
missing detail with a short placeholder in square brackets, e.g. "I installed
[which app] on [which phone]". If nothing important is missing, the feedback
says so and the rewrite is the message unchanged."""

SPOKEN_NOTE = """This message was spoken aloud and transcribed automatically. Ignore
filler words (um, uh, like, you know), false starts and small transcription
errors: don't flag them, and leave them out of the rewrite."""

SCHEMA = {
    "type": "object",
    "properties": {
        "gaps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "phrase": {"type": "string"},
                    "missing": {"type": "array", "items": {"type": "string"}},
                    "why_it_matters": {"type": "string"},
                },
                "required": ["phrase", "missing", "why_it_matters"],
                "additionalProperties": False,
            },
        },
        "questions": {"type": "array", "items": {"type": "string"}},
        "clarity": {"type": "integer"},
        "feedback": {"type": "string"},
        "suggested_rewrite": {"type": "string"},
    },
    "required": ["gaps", "questions", "clarity", "feedback", "suggested_rewrite"],
    "additionalProperties": False,
}

SETTING_TEXT = {
    "remote": "phone call, text or email: the listener cannot see anything",
    "in-person": "side by side: the listener can see the screen and pointing",
    "ai": "talking to an AI assistant with no memory of other conversations",
}


class ClaudeError(RuntimeError):
    """The Claude pass could not produce a result."""


def build_prompt(message: str, background: str = "", setting: str = "remote",
                 context: str = "", spoken: bool = False) -> str:
    parts = [f"Speaker/listener background: {background or 'unknown'}",
             f"Conversation setting: {SETTING_TEXT.get(setting, setting)}"]
    if spoken:
        parts.append(SPOKEN_NOTE)
    if context.strip():
        parts.append(f"Earlier conversation the listener can see:\n<context>\n{context}\n</context>")
    parts.append(f"Message:\n<message>\n{message}\n</message>")
    return "\n\n".join(parts)


def analyze_with_claude(message: str, background: str = "", setting: str = "remote",
                        context: str = "", model: str = DEFAULT_MODEL,
                        effort: str = DEFAULT_EFFORT, client=None, spoken: bool = False) -> dict:
    """Ask Claude for a deeper read.

    Returns {"gaps", "questions", "clarity", "feedback", "suggested_rewrite"}.
    ``spoken`` says the message is a speech transcript, so filler words and
    transcription slips are ignored.
    """
    if client is None:
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover
            raise ClaudeError("Install the optional dependency: pip install 'unsaid[llm]'") from e
        client = anthropic.Anthropic()

    resp = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        system=SYSTEM,
        output_config={"effort": effort,
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        # If a safety classifier declines, retry on a fallback model in the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": build_prompt(message, background, setting, context, spoken)}],
    )
    if resp.stop_reason == "refusal":
        raise ClaudeError("Claude declined to analyze this message.")
    if resp.stop_reason == "max_tokens":
        raise ClaudeError("Claude's answer was cut off before it finished.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ClaudeError(f"Claude returned something that isn't JSON: {text[:200]!r}") from e


# ---------------------------------------------------------------------------
# Logic extraction: turn a conversation into true/false statements
# ---------------------------------------------------------------------------
LOGIC_SYSTEM = """You turn a message or conversation into propositional logic, so that a
separate checker can test, exactly, whether its conclusions follow.

1. atoms: short, plain, self-contained statements that are definitely either
   true or false, e.g. "the app is installed on Mom's phone". Give each an id:
   A, B, C, ... Never put a negation inside an atom: write the positive
   statement and use ~ in formulas. Reuse one atom for the same statement
   even if it is worded differently. At most 12 atoms.
2. premises: only what the speakers actually say or clearly assert, each with
   a formula over atom ids and the speaker's own words.
3. assumptions: everything the reasoning silently relies on that nobody said:
   background beliefs, context taken for granted, trust in a source, causal
   links ("installing it as told makes it work"), what words like "it" or
   "the usual" refer to. Take nothing for granted: anything a conclusion
   needs that was not said goes here, never in premises, even if it is
   probably true. Each has a formula, a plain sentence, and why it matters.
4. conclusions: what a speaker concludes, claims, or asks the listener to
   accept, explicit ("so", "therefore", "must") or implicit.
5. informal_flaws: problems propositional logic cannot capture: ambiguity,
   vague words, equivocation, appeals to authority, unclear references.
   Quote the words and say what is wrong.

Formula syntax: atom ids (A, B, C1), ~ not, & and, | or, -> if-then,
<-> if-and-only-if, parentheses. Example: "A & ~B -> C".

Do not judge whether the conclusions follow: the checker does that."""

_STATEMENT = {
    "type": "object",
    "properties": {"formula": {"type": "string"}, "text": {"type": "string"}},
    "required": ["formula", "text"],
    "additionalProperties": False,
}
LOGIC_SCHEMA = {
    "type": "object",
    "properties": {
        "atoms": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "string"}, "text": {"type": "string"}},
            "required": ["id", "text"], "additionalProperties": False}},
        "premises": {"type": "array", "items": _STATEMENT},
        "assumptions": {"type": "array", "items": {
            "type": "object",
            "properties": {"formula": {"type": "string"}, "text": {"type": "string"},
                           "why": {"type": "string"}},
            "required": ["formula", "text", "why"], "additionalProperties": False}},
        "conclusions": {"type": "array", "items": _STATEMENT},
        "informal_flaws": {"type": "array", "items": {
            "type": "object",
            "properties": {"quote": {"type": "string"}, "problem": {"type": "string"}},
            "required": ["quote", "problem"], "additionalProperties": False}},
    },
    "required": ["atoms", "premises", "assumptions", "conclusions", "informal_flaws"],
    "additionalProperties": False,
}


def argument_from_dict(data: dict, source: str = "claude"):
    """Build a checkable Argument from Claude's (or any) JSON extraction."""
    from .logic import Argument, FormulaError, Statement, parse

    try:
        atoms = {a["id"].strip(): a["text"].strip() for a in data.get("atoms", [])}
        premises = [Statement(parse(p["formula"]), p["text"], "stated") for p in data.get("premises", [])]
        conclusions = [Statement(parse(c["formula"]), c["text"], "conclusion")
                       for c in data.get("conclusions", [])]
        candidates = [Statement(parse(a["formula"]), a["text"], "assumed", "context")
                      for a in data.get("assumptions", [])]
        arg = Argument(atoms, premises, conclusions, candidates,
                       list(data.get("informal_flaws", [])), source=source)
        arg.validate()
    except (FormulaError, KeyError, TypeError, AttributeError) as e:
        raise ClaudeError(f"Claude's logic extraction couldn't be read: {e}") from e
    return arg


def extract_argument_with_claude(message: str, background: str = "", setting: str = "remote",
                                 context: str = "", model: str = DEFAULT_MODEL,
                                 effort: str = DEFAULT_EFFORT, client=None, spoken: bool = False):
    """Ask Claude to turn ``message`` into atoms, premises, assumptions and conclusions."""
    if client is None:
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover
            raise ClaudeError("Install the optional dependency: pip install 'unsaid[llm]'") from e
        client = anthropic.Anthropic()

    resp = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        system=LOGIC_SYSTEM,
        output_config={"effort": effort,
                       "format": {"type": "json_schema", "schema": LOGIC_SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": build_prompt(message, background, setting, context, spoken)}],
    )
    if resp.stop_reason == "refusal":
        raise ClaudeError("Claude declined to analyze this message.")
    if resp.stop_reason == "max_tokens":
        raise ClaudeError("Claude's answer was cut off before it finished.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ClaudeError(f"Claude returned something that isn't JSON: {text[:200]!r}") from e
    return argument_from_dict(data)
