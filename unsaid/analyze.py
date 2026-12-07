"""Turn raw gaps into a ranked, context-aware report.

Core idea: vagueness is not always a problem. "It" is perfectly clear when you
are standing next to someone pointing at a screen, and useless over the phone.
So every gap is re-weighted by the *setting* of the conversation and by how much
background the listener shares with the speaker.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from .detectors import Gap, detect

SETTINGS = ("remote", "in-person", "ai")

# How much each setting lets the listener recover a gap on their own.
# 1.0 = gap matters fully, lower = listener can probably fill it in.
SETTING_FACTOR = {
    "remote": {},  # phone/text: nothing is visible, every gap counts
    "in-person": {"unresolved-reference": 0.3, "vague-object": 0.5, "hidden-details": 0.7},
    "ai": {"back-reference": 1.6, "unresolved-reference": 1.4, "vague-object": 1.3},
    # An AI assistant has no memory of your other conversations and can't see
    # your screen, so back-references are the worst offenders.
}

SHARED_FACTOR = {"low": 1.2, "medium": 1.0, "high": 0.6}

THRESHOLD = 0.5  # gaps scoring below this are reported as "probably fine"


@dataclass
class Report:
    message: str
    setting: str
    shared: str
    gaps: list[Gap]          # gaps worth asking about, highest score first
    fine: list[Gap]          # gaps the listener can probably resolve alone
    context: str = ""

    @property
    def clarity(self) -> float:
        """0-100: how well the message stands on its own for this listener.

        Missing-context "burden" per word, squashed with exp so the score falls
        quickly at first and never goes negative. 100 = nothing important missing.
        """
        burden = sum(g.score for g in self.gaps)
        words = max(len(self.message.split()), 1)
        return round(100 * math.exp(-3 * burden / words), 1)

    @property
    def verdict(self) -> str:
        c = self.clarity
        if c >= 85:
            return "clear"
        if c >= 70:
            return "mostly clear"
        if c >= 45:
            return "needs context"
        return "hard to act on"

    def questions(self, n: int = 3) -> list[tuple[str, Gap]]:
        """The top ``n`` distinct questions, each with the gap it recovers."""
        out: list[tuple[str, Gap]] = []
        for g in self.gaps:
            if g.question not in (q for q, _ in out):
                out.append((g.question, g))
            if len(out) == n:
                break
        return out

    def top_questions(self, n: int = 3) -> list[str]:
        return [q for q, _ in self.questions(n)]

    def clarify(self, answers: dict[str, str]) -> str:
        """Rewrite the message with answers attached to the phrases they explain.

        ``answers`` maps a question (from :meth:`top_questions`) to the speaker's
        answer. Each answer is inserted in brackets right after the first
        occurrence of the phrase that raised the question, so the result reads
        as the original sentence with the missing context filled in.
        """
        inserts: list[tuple[int, str]] = []
        for q, g in self.questions(n=len(self.gaps)):
            a = answers.get(q, "").strip()
            if a:
                inserts.append((g.spans[0][1], f" [{a}]"))
        out = self.message
        for pos, text in sorted(inserts, reverse=True):
            out = out[:pos] + text + out[pos:]
        return out

    def to_dict(self) -> dict:
        return {
            "message": self.message,
            "setting": self.setting,
            "shared_context": self.shared,
            "clarity": self.clarity,
            "verdict": self.verdict,
            "top_questions": self.top_questions(),
            "gaps": [asdict(g) for g in self.gaps],
            "probably_fine": [asdict(g) for g in self.fine],
        }


def analyze(message: str, setting: str = "remote", shared: str = "medium",
            context: str | list[str] = "") -> Report:
    """Find what ``message`` leaves unsaid, for a listener in ``setting``.

    ``context`` is earlier conversation (a string or a list of messages) that
    the listener can also see; names in it count as already said.
    """
    if setting not in SETTINGS:
        raise ValueError(f"setting must be one of {SETTINGS}")
    if shared not in SHARED_FACTOR:
        raise ValueError(f"shared must be one of {tuple(SHARED_FACTOR)}")
    if not isinstance(context, str):
        context = "\n".join(context)

    gaps = detect(message, context)
    factors = SETTING_FACTOR[setting]
    for g in gaps:
        g.score = round(g.weight * factors.get(g.category, 1.0) * SHARED_FACTOR[shared], 2)

    gaps.sort(key=lambda g: (-g.score, g.start))
    keep = [g for g in gaps if g.score >= THRESHOLD]
    fine = [g for g in gaps if g.score < THRESHOLD]
    return Report(message, setting, shared, keep, fine, context)
