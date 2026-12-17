"""Phrase-first word-cloud extraction.

Strategy (deliberately different from traditional keyword extraction)
-------------------------------------------------------------------
* A non-empty answer box is the unit of meaning.
* If the cleaned answer is at most ``WORD_CLOUD_MAX_PHRASE_CHARS`` characters
  long, it is kept **whole** — a short sentence is not split into keywords.
* Only answers longer than that limit are split.  Splitting happens at
  punctuation / symbol boundaries first, then at jieba word boundaries, into
  chunks of at most the same character limit.  A chunk is never emitted as a
  one-character fragment.
* Pure-filler responses (for example 不知道 / 我觉得 / 的) and exact entries in
  ``extra_stopwords.txt`` are skipped.  Filler words at the edges of a long
  sentence's chunks are trimmed, but filler inside a useful phrase is kept so
  the phrase stays natural.
* Frequency is the number of answer boxes in which the final phrase occurs.

Consequences / trade-offs:
* A short answer such as "我喜欢人工智能和机器学习" stays one entry.  It does
  not contribute separate "人工智能" / "机器学习" entries; those appear only if
  students actually wrote them as complete answers (or as pieces of long
  sentences).
* Different wordings count separately.  A phrase cloud is not a semantic
  normaliser: "ai" and "人工智能" are two entries.
* jieba is used only where necessary: for filler detection and for splitting
  overlong sentences.  Its dictionary can still split a new word or slang
  incorrectly; add such words to ``custom_words.txt``.
* Long sentences can produce slightly awkward chunk boundaries.  That is the
  necessary cost of keeping cloud entries bounded and avoiding fragments.

The raw answers are always stored in SQLite.  Phrase extraction only happens
when the admin dashboard builds statistics.
"""

from __future__ import annotations

import logging
import re
import shutil
import threading
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Iterable

import jieba

from constants import WORD_CLOUD_LIMIT, WORD_CLOUD_MAX_PHRASE_CHARS

jieba.setLogLevel(logging.ERROR)

URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
SPACE_RE = re.compile(r"\s+")
# Remove only spaces between two CJK characters.  Latin word spaces are kept.
CJK_CJK_SPACE_RE = re.compile(r"(?<=[\u3400-\u9fff])[ \t]+(?=[\u3400-\u9fff])")

MIN_SPLIT_PHRASE_CHARS = 2

# Grammar-level function words.  Content words (for example 喜欢, 方法, 结果,
# 问题, 开始) are intentionally NOT here, so a complete short answer is kept
# whenever it carries meaning.  The same set is used for:
#   1. dropping answers made only of filler words;
#   2. trimming function words from the two ends of a chunk created by
#      splitting an overly long sentence.
FILLER_TOKENS = set(
    """
    的 地 得 了 着 过 所 之 其 而 且 并 但 却 也 都 就 又 再 才 只 很 太 更 最
    还 是 在 有 和 与 及 或 把 被 让 给 对 从 到 向 往 于 以 为 由 因为 所以
    如果 那么 虽然 但是 不过 然而 而且 并且 然后 接着 于是 同时 另外 此外
    或者 还是 还有 以及 关于 对于 通过 根据 按照 由于 为了 除了 等等 之类
    吧 吗 呢 啊 呀 哦 嗯 哈 嘛 啦 哇 呃
    我 你 他 她 它 我们 你们 他们 她们 它们 大家 自己 这个 那个 这些 那些
    这样 那样 这里 那里 什么 怎么 怎样 怎么样 为什么 哪里 哪个 哪些 多少 谁
    一个 一些 一点 一下 一种 一样 一直 一起 一边 一定 别的
    觉得 感觉 认为 可以 可能 应该 需要 能够 必须 会 能 想
    其实 确实 当然 也许 大概 好像 似乎 几乎 差不多 有点 有些 很多 许多 不少
    所有 全部 每 各 某 另外 其他 其它 其中
    the a an and or but is are was were be been being am i you he she it we
    they me him her us them my your his its our their this that these those of
    to in on at for with as by from so very really just can could will would
    should do does did have has had not no yes what which who whom how why when
    where about into than then there here too also if because while some any
    all more most much many
    """.split()
)

FILLER_PHRASES = set(
    """
    不知道 不清楚 不太清楚 不怎么清楚 没什么 没有 没有想法 没想法 没啥 没啥想法
    无 不会 不懂 不确定 说不上来 随便 都可以 都行 还行 一般 还好 忘了 忘记了
    没想好 无所谓 没有意见 没意见 没什么意见 就那样 一般般 都可以吧 还行吧
    不知道啊 不知道呢 我觉得 我认为 我感觉
    """.split()
)

DEFAULT_CUSTOM_WORDS = """# 每行一个自定义词，重启/重新部署后生效。
# 只有在回答超过 16 字、需要切分时，这些词才会帮助 jieba 尽量保持词组完整；
# 不超过 16 字的短回答始终整条保留，不需要经过分词。
机器学习
深度学习
神经网络
大语言模型
数据可视化
项目式学习
合作学习
跨学科学习
核心素养
"""

DEFAULT_EXTRA_STOPWORDS = """# 每行一个需要“整条忽略”的词或短句，重启/重新部署后生效。
# 只有整个候选词条与它完全相同才会被过滤；例如写了“老师”，
# 不会把“老师讲解”这样的完整短语一起删掉。
# 例：不知道
# 例：随便
# 例：这个问题
"""


def _is_edge_noise(ch: str) -> bool:
    return ch.isspace() or unicodedata.category(ch).startswith("P")


def strip_edge_punctuation(text: str) -> str:
    """Trim whitespace and punctuation only at the two ends of a phrase."""

    start = 0
    end = len(text)
    while start < end and _is_edge_noise(text[start]):
        start += 1
    while end > start and _is_edge_noise(text[end - 1]):
        end -= 1
    return text[start:end]


def normalize_answer(text: str) -> str:
    """Normalise an answer without splitting it into words.

    - NFKC (full-width letters/punctuation -> normal forms)
    - remove URLs and e-mail addresses
    - drop invisible format characters
    - collapse whitespace; drop spaces between two Chinese characters
    - lowercase ASCII/Latin for stable frequency counts
    - strip punctuation only at the two ends
    """

    value = unicodedata.normalize("NFKC", str(text or ""))
    value = URL_RE.sub(" ", value)
    value = EMAIL_RE.sub(" ", value)
    value = "".join(
        ch for ch in value if unicodedata.category(ch) != "Cf"
    )
    value = SPACE_RE.sub(" ", value).strip()
    # Keep the student's words, but avoid "人工 智能" and "人工智能" becoming
    # two separate cloud entries.
    value = CJK_CJK_SPACE_RE.sub("", value)
    value = value.lower()
    return strip_edge_punctuation(value)


def _has_word_content(text: str) -> bool:
    return any(ch.isalnum() for ch in text)


class WordAnalyzer:
    """Lazy phrase extractor using jieba only when a long answer must split."""

    def __init__(
        self,
        data_dir: Path,
        defaults_dir: Path | None = None,
        max_phrase_chars: int = WORD_CLOUD_MAX_PHRASE_CHARS,
    ):
        self.data_dir = Path(data_dir)
        # On a hosted platform DATA_DIR points at a persistent volume.  The
        # repository's data/*.txt files are copied there on first startup.
        self.defaults_dir = Path(defaults_dir) if defaults_dir else self.data_dir
        self.custom_words_path = self.data_dir / "custom_words.txt"
        self.extra_stopwords_path = self.data_dir / "extra_stopwords.txt"
        self.max_phrase_chars = max(4, int(max_phrase_chars))
        self._lock = threading.Lock()
        self._loaded = False
        self._extra_stopwords: set[str] = set()

    # ------------------------------------------------------------------
    # Resource files and lazy dictionary loading
    # ------------------------------------------------------------------
    def ensure_resource_files(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        resources = (
            (self.custom_words_path, "custom_words.txt", DEFAULT_CUSTOM_WORDS),
            (
                self.extra_stopwords_path,
                "extra_stopwords.txt",
                DEFAULT_EXTRA_STOPWORDS,
            ),
        )
        for target, name, fallback in resources:
            if target.exists():
                continue
            source = self.defaults_dir / name
            if source.exists() and source.resolve() != target.resolve():
                try:
                    shutil.copyfile(source, target)
                    continue
                except OSError:
                    pass
            target.write_text(fallback, encoding="utf-8")

    @staticmethod
    def _read_lines(path: Path) -> list[str]:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError:
            return []
        lines: list[str] = []
        for line in text.splitlines():
            value = line.strip()
            if not value or value.startswith("#"):
                continue
            lines.append(value)
        return lines

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            self.ensure_resource_files()
            for word in self._read_lines(self.custom_words_path):
                # Helps jieba keep a domain phrase intact when splitting a
                # long sentence.  Whole short answers bypass jieba anyway.
                jieba.add_word(word, freq=20000)
            self._extra_stopwords = {
                normalized
                for normalized in (
                    normalize_answer(word)
                    for word in self._read_lines(self.extra_stopwords_path)
                )
                if normalized
            }
            self._loaded = True

    # ------------------------------------------------------------------
    # Validation / phrase extraction
    # ------------------------------------------------------------------
    def _tokens(self, text: str) -> list[str]:
        return [token.strip() for token in jieba.cut(text) if token.strip()]

    @staticmethod
    def _is_filler_token(token: str) -> bool:
        return token in FILLER_TOKENS or token in FILLER_PHRASES

    def _is_filler_phrase(self, text: str) -> bool:
        if not text or not _has_word_content(text):
            return True
        if text in self._extra_stopwords or text in FILLER_PHRASES:
            return True
        tokens = self._tokens(text)
        return bool(tokens) and all(self._is_filler_token(token) for token in tokens)

    def _whole_phrase(self, normalized: str) -> str | None:
        if not normalized or not _has_word_content(normalized):
            return None
        if self._is_filler_phrase(normalized):
            return None
        return normalized

    def _groups_from_tokens(self, tokens: list[str]) -> list[list[str]]:
        """Merge jieba tokens into bounded chunks, flushing at punctuation."""

        max_len = self.max_phrase_chars
        groups: list[list[str]] = []
        current: list[str] = []
        current_len = 0
        pending_space = False

        def flush() -> None:
            nonlocal current, current_len, pending_space
            if current:
                groups.append(current)
            current = []
            current_len = 0
            pending_space = False

        def push_token(token: str) -> None:
            nonlocal current, current_len, pending_space
            separator_len = 1 if (pending_space and current) else 0
            if current and current_len + separator_len + len(token) > max_len:
                flush()
                separator_len = 0

            if len(token) > max_len:
                # Very long unbroken Latin words etc.  Split them silently to
                # respect the hard length cap.
                flush()
                while len(token) > max_len:
                    groups.append([token[:max_len]])
                    token = token[max_len:]
                if token:
                    current[:] = [token]
                    current_len = len(token)
                pending_space = False
                return

            if separator_len:
                current.append(" ")
            current.append(token)
            current_len += separator_len + len(token)
            pending_space = False

        for raw_token in tokens:
            if raw_token.isspace():
                if current:
                    pending_space = True
                continue
            token = raw_token.strip()
            if not token:
                continue
            if not _has_word_content(token):
                # Punctuation / symbols are natural clause boundaries for a
                # long answer.  They are not kept in the split answer.
                flush()
                continue
            push_token(token)
        flush()
        return groups

    def _clean_group(self, group: list[str]) -> str | None:
        tokens = list(group)
        while tokens and tokens[0].isspace():
            tokens.pop(0)
        while tokens and tokens[-1].isspace():
            tokens.pop()

        # Trim only whole filler tokens at the edges.  Content words and filler
        # inside a phrase remain, preserving natural wording.
        while tokens and not tokens[0].isspace() and self._is_filler_token(tokens[0]):
            tokens.pop(0)
            while tokens and tokens[0].isspace():
                tokens.pop(0)
        while tokens and not tokens[-1].isspace() and self._is_filler_token(tokens[-1]):
            tokens.pop()
            while tokens and tokens[-1].isspace():
                tokens.pop()

        text = strip_edge_punctuation("".join(tokens).strip())
        if len(text) < MIN_SPLIT_PHRASE_CHARS:
            return None
        if not _has_word_content(text):
            return None
        if self._is_filler_phrase(text):
            return None
        return text

    def _split_long_answer(self, normalized: str) -> list[str]:
        tokens = list(jieba.cut(normalized))
        phrases: list[str] = []
        for group in self._groups_from_tokens(tokens):
            phrase = self._clean_group(group)
            if phrase:
                phrases.append(phrase)
        return phrases

    def extract_phrases(self, raw: str) -> list[str]:
        """Return the cloud entries contributed by one answer box."""

        self._ensure_loaded()
        normalized = normalize_answer(raw)
        if not normalized:
            return []
        if len(normalized) <= self.max_phrase_chars:
            phrase = self._whole_phrase(normalized)
            return [phrase] if phrase else []
        return self._split_long_answer(normalized)

    def analyze(
        self,
        texts: Iterable[str],
        limit: int = WORD_CLOUD_LIMIT,
    ) -> list[dict[str, object]]:
        """Return ``[{"name": phrase, "value": count}, ...]`` sorted descending."""

        self._ensure_loaded()
        counts: Counter[str] = Counter()
        for raw in texts:
            if not raw:
                continue
            for phrase in self.extract_phrases(str(raw)):
                counts[phrase] += 1
        ordered = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
        return [
            {"name": phrase, "value": count}
            for phrase, count in ordered[: max(1, int(limit))]
        ]
