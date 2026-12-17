"""Shared constants for 课堂快问."""

from __future__ import annotations

APP_NAME = "课堂快问"
APP_TAGLINE = "实时课堂短问卷"

KINDS = ("text", "single", "multiple")
KIND_LABELS = {
    "text": "开放文本",
    "single": "单选",
    "multiple": "多选",
}

MIN_OPTIONS = 2
MAX_OPTIONS = 10
QUESTION_MAX_LENGTH = 300
OPTION_MAX_LENGTH = 120
MAX_TEXT_BOXES = 5
MIN_TEXT_BOXES = 1
TEXT_ANSWER_MAX_LENGTH = 200

SURVEY_ID_LENGTH = 8
# Excludes 0/o and 1/l so an ID read aloud is unambiguous.
SURVEY_ID_ALPHABET = "23456789abcdefghijkmnpqrstuvwxyz"

PUBLIC_BASE_MAX_LENGTH = 300
WORD_CLOUD_LIMIT = 40
# Short answers up to this length stay whole; only longer sentences are split,
# and every split piece stays at or below this length.
WORD_CLOUD_MAX_PHRASE_CHARS = 16
