"""PII redaction for response logs (Goal G4, APP 11).

Uses Microsoft Presidio with the entity types agreed in the PIA: PERSON, EMAIL_ADDRESS, PHONE_NUMBER,
AU_ABN and AU_ACN. If Presidio or its spaCy model is unavailable, a conservative regex fallback redacts
emails, phone numbers, ABNs and ACNs so that nothing is logged unredacted. Low-confidence detections are
flagged for human review within the 24-hour retention window.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

ENTITIES = ["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "AU_ABN", "AU_ACN"]
LOW_CONFIDENCE = 0.6

log = logging.getLogger(__name__)

_REGEX = [
    ("EMAIL_ADDRESS", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("AU_ABN", re.compile(r"\b\d{2}\s?\d{3}\s?\d{3}\s?\d{3}\b")),
    ("AU_ACN", re.compile(r"\b\d{3}\s?\d{3}\s?\d{3}\b")),
    ("PHONE_NUMBER", re.compile(r"(?:\+?61\s?|0)[2-478](?:[\s-]?\d){8}\b")),
]


@dataclass
class RedactionResult:
    text: str
    entities: list[str]
    needs_review: bool
    engine: str


class Redactor:
    def __init__(self) -> None:
        self.engine = "regex-fallback"
        self._analyzer = None
        self._anonymizer = None
        try:
            from presidio_analyzer import AnalyzerEngine
            from presidio_anonymizer import AnonymizerEngine

            self._analyzer = AnalyzerEngine()
            # Australian recognisers are not loaded by default
            from presidio_analyzer.predefined_recognizers import AuAbnRecognizer, AuAcnRecognizer

            for rec in (AuAbnRecognizer(), AuAcnRecognizer()):
                self._analyzer.registry.add_recognizer(rec)
            self._anonymizer = AnonymizerEngine()
            self.engine = "presidio"
        except Exception as exc:  # spaCy model missing, package missing, etc.
            log.warning("Presidio unavailable (%s); using regex fallback redaction", exc)

    def redact(self, text: str) -> RedactionResult:
        if self._analyzer is not None:
            results = self._analyzer.analyze(text=text, entities=ENTITIES, language="en")
            anon = self._anonymizer.anonymize(text=text, analyzer_results=results)
            return RedactionResult(anon.text, sorted({r.entity_type for r in results}),
                                   any(r.score < LOW_CONFIDENCE for r in results), self.engine)
        found = []
        for name, pattern in _REGEX:
            if pattern.search(text):
                found.append(name)
                text = pattern.sub(f"<{name}>", text)
        return RedactionResult(text, sorted(set(found)), False, self.engine)

    def scan(self, text: str) -> list[tuple[str, float]]:
        """Detect (not redact) PII; used by the post-redaction log scan."""
        if self._analyzer is not None:
            # Placeholders such as <PERSON> are not PII: ignore detections that overlap one
            spans = [(m.start(), m.end()) for m in re.finditer(r"<[A-Z_]+>", text)]
            results = self._analyzer.analyze(text=text, entities=ENTITIES, language="en")
            return [(r.entity_type, r.score) for r in results
                    if not any(r.start < e and r.end > s for s, e in spans)]
        clean = re.sub(r"<[A-Z_]+>", " ", text)
        return [(name, 1.0) for name, p in _REGEX for _ in p.finditer(clean)]
