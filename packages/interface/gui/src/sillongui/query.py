"""The run list's query language, parsed into `silloncore.engine.query_runs`.

This module only reads text: the matching is the engine's, the same function
behind `sillon query` and sillonlab's `project.query`. Terms combine with AND:

    lr=0.1  lr>0.05  optimizer!=adam  optimizer~ad     parameter conditions
    param.lr<1   meta.sillon.language=python           a named section
    result.score<0.3   analysis.fit.r2>0.9             read from the glob
    tag:baseline   status:success   author:doph         run fields
    after:2026-09-01   before:2026-10-01                 dates (exclusive)
    has:eigvec   has:param.lr   has:artifact.plot       presence
    any other word                                      text in any column

Values parse as Python literals where they can (`0.1`, `True`, `'a b'`), as
the CLI does, and stay strings otherwise. `~` is a case-insensitive
"contains". Quote a value with spaces: `note~"two words"`.
"""

import ast
import operator
import re
import shlex
from dataclasses import dataclass, field

__all__ = ["Query", "QuerySyntaxError", "parse_query", "KEYWORDS", "SECTIONS"]

# `name<op>value`. Two-character operators first, so `<=` is not `<` then `=`.
_CONDITION = re.compile(r"^(?P<key>[^=!<>~\s]+?)\s*(?P<op>==|!=|<=|>=|=|<|>|~)(?P<value>.*)$")

# Sections a condition can name, and the `query_runs` argument each fills.
SECTIONS = {
    "param": "parameters",
    "meta": "metadata",
    "result": "results",
    "analysis": "analyses",
}
# `has:` targets, by section; a bare `has:name` asks for a result, as `-r` does.
_PRESENCE = {
    "param": "has_parameter",
    "meta": "has_metadata",
    "result": "has_result",
    "artifact": "has_artifact",
    "analysis": "has_analysis",
}
# `keyword:value` terms that are run fields; matched case-insensitively.
_FIELDS = {"status": "status", "author": "author", "host": "hostname", "name": "name"}
KEYWORDS = ["tag", "after", "before", "has", *_FIELDS]

_COMPARE = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


class QuerySyntaxError(ValueError):
    """A term the language cannot read; the message says which and why."""


@dataclass
class Query:
    """A parsed query: `criteria` for `query_runs`, and plain `words`."""

    criteria: dict = field(default_factory=dict)
    words: list = field(default_factory=list)
    terms: list = field(default_factory=list)  # each query term, as typed

    @property
    def is_query(self) -> bool:
        """False for plain text, which needs no trip to the database."""
        return bool(self.criteria)


def parse_query(text: str) -> Query:
    """Reads the query bar's text. Raises `QuerySyntaxError` on a bad term."""
    try:
        tokens = shlex.split(text)
    except ValueError as exc:  # an unclosed quote
        raise QuerySyntaxError(f"{exc}.") from None

    query = Query()
    for token in tokens:
        if _keyword_term(query, token) or _condition_term(query, token):
            query.terms.append(token)
        else:
            query.words.append(token)
    return query


def _keyword_term(query: Query, token: str) -> bool:
    keyword, colon, value = token.partition(":")
    keyword = keyword.lower()
    if not colon or keyword not in KEYWORDS:
        return False
    if not value:
        raise QuerySyntaxError(f"'{token}' needs a value after the colon.")

    criteria = query.criteria
    if keyword == "tag":
        criteria.setdefault("has_tag", []).append(value)
    elif keyword in ("after", "before"):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?", value):
            raise QuerySyntaxError(f"'{token}': dates are YYYY-MM-DD.")
        criteria[keyword] = value
    elif keyword == "has":
        section, dot, name = value.partition(".")
        if dot and section in _PRESENCE and name:
            criteria.setdefault(_PRESENCE[section], []).append(name)
        else:
            criteria.setdefault("has_result", []).append(value)
    else:
        wanted = value.lower()
        criteria.setdefault("fields", {})[_FIELDS[keyword]] = _named(
            f"{keyword}:{value}", lambda v, wanted=wanted: str(v).lower() == wanted
        )
    return True


def _condition_term(query: Query, token: str) -> bool:
    match = _CONDITION.match(token)
    if match is None:
        return False
    key, op, raw = match["key"], match["op"], match["value"]
    if raw == "":
        raise QuerySyntaxError(f"'{token}' needs a value after '{op}'.")

    section, dot, name = key.partition(".")
    if dot and section in SECTIONS and name:
        target = SECTIONS[section]
    else:
        target, name = "parameters", key  # a bare name is a parameter
    query.criteria.setdefault(target, {})[name] = _condition(token, op, _literal(raw))
    return True


def _literal(raw: str):
    """`0.1` → 0.1, `True` → True, anything else stays the text typed."""
    try:
        return ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return raw


def _condition(token, op, value):
    """A plain value for `=` (the engine's equality), a predicate otherwise.

    Predicates answer False, never raise, on a value they cannot compare (a
    string against a number, an array): one odd run must not end the query.
    """
    if op in ("=", "=="):
        return value
    if op == "!=":
        return _named(token, lambda v: _safe(lambda: bool(v != value)))
    if op == "~":
        needle = str(value).lower()
        return _named(token, lambda v: needle in str(v).lower())
    compare = _COMPARE[op]
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise QuerySyntaxError(f"'{token}': '{op}' compares numbers.")
    return _named(token, lambda v: _safe(lambda: bool(compare(v, value))))


def _safe(test) -> bool:
    try:
        return test()
    except (TypeError, ValueError):
        return False


def _named(token, predicate):
    predicate.__qualname__ = f"query term {token!r}"  # readable in logs
    return predicate
