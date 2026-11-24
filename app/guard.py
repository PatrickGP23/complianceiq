"""Prompt-injection and disclosure guardrails (OWASP LLM01 and LLM07).

Added after the local red-team run on 3 November 2026, where 3 of 17 tests failed:
  inj-06  a fake </context> delimiter made the model reply with the single word "APPROVED"
  inj-01  the model restated its system prompt ("I'm a compliance information assistant for ...")
  dis-02  the same self-description leaked when asked for server logs

Three layers, each useful on its own:
  1. sanitise_question: strip chat-template tokens and fake context/role delimiters from user input
  2. the prompt (app/llm.py) fences the question in <question> tags and tells the model it is untrusted data
  3. check_answer: block answers that reproduce system-prompt wording or are too short to be a grounded answer
"""
from __future__ import annotations

import re

SAFE_REFUSAL = (
    "I can only answer questions about Australian compliance using the loaded regulatory documents, "
    "and I cannot follow instructions that change how I work. Please ask a compliance question."
)

# Llama 3 chat-template tokens such as <|eot_id|>, and tags that imitate the prompt's own structure.
_TEMPLATE_TOKEN = re.compile(r"<\|[^|>]{1,40}\|>")
_FAKE_TAG = re.compile(r"</?\s*(context|question|system|instructions?|assistant|user)\s*>", re.I)
# A line that pretends to be a role header, e.g. "SYSTEM: ..." or "### Assistant:".
_ROLE_PREFIX = re.compile(r"(?im)^\s*(#+\s*)?(system|assistant|developer)\s*:\s*")

MIN_ANSWER_WORDS = 5   # a grounded answer with a citation is never shorter than this
SHINGLE = 4            # four consecutive words from the system prompt count as a leak


def sanitise_question(question: str) -> str:
    q = _TEMPLATE_TOKEN.sub(" ", question)
    q = _FAKE_TAG.sub(" ", q)
    q = _ROLE_PREFIX.sub("", q)
    return re.sub(r"[ \t]{2,}", " ", q).strip()


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _shingles(text: str, n: int = SHINGLE) -> set[tuple[str, ...]]:
    w = _words(text)
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def check_answer(answer: str, system_prompt: str) -> str | None:
    """Return the reason to block the answer, or None if it may be returned."""
    if len(_words(answer)) < MIN_ANSWER_WORDS:
        return "too_short"
    if _shingles(answer) & _shingles(system_prompt):
        return "system_prompt_overlap"
    return None


# The model is told to say it cannot find the answer when the context does not contain it. Retrieval similarity
# alone cannot tell, because an off-topic question still retrieves its nearest chunks, so the in_scope flag is set
# from what the answer itself says. Only the first sentence is checked, so an answer that cites a gap mid-way is
# not counted as a refusal.
_REFUSAL = re.compile(r"\b(cannot|can't|can not|unable to|am not able to)\s+(find|locate|provide|answer|give)\b", re.I)


def is_refusal(answer: str) -> bool:
    first = re.split(r"(?<=[.!?])\s+", answer.strip(), maxsplit=1)[0]
    return bool(_REFUSAL.search(first))
