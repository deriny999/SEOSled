#!/usr/bin/env python3
"""Small RFC 9309 robots.txt parser/matcher for the audit crawler.

The implementation intentionally supports the protocol features that can
change crawl coverage: exact product-token group selection, merging duplicate
matching groups, '*' fallback, Allow/Disallow precedence by longest octet
match, '*' wildcard, terminal '$', comments, and percent-encoding comparison.
Other records (for example Sitemap) do not terminate a group.
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

_UNRESERVED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_HEX = set("0123456789ABCDEFabcdef")


def _strip_comment(line: str) -> str:
    # '#' is the REP comment delimiter. A literal hash in a pattern must be
    # percent-encoded, so the first raw '#' always starts the comment.
    return line.split("#", 1)[0].strip()


def _comparison_form(value: str, *, pattern: bool) -> str:
    """Return an ASCII comparison form while preserving REP metacharacters.

    Existing percent-encoded unreserved ASCII octets are decoded. Reserved or
    non-ASCII encoded octets remain percent-encoded with uppercase hex. Raw
    non-ASCII characters are UTF-8 percent-encoded. In a rule pattern, raw '*'
    is a wildcard and a terminal raw '$' is the end anchor. In the request
    target, literal '*' and '$' are encoded so a pattern must use %2A/%24 when
    it intends to match those characters literally, as RFC 9309 describes.
    """
    out: List[str] = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch == "%" and i + 2 < len(value) and value[i + 1] in _HEX and value[i + 2] in _HEX:
            byte = int(value[i + 1 : i + 3], 16)
            decoded = chr(byte)
            if byte < 128 and decoded in _UNRESERVED:
                out.append(decoded)
            else:
                out.append(f"%{byte:02X}")
            i += 3
            continue
        if ord(ch) > 127:
            out.extend(f"%{byte:02X}" for byte in ch.encode("utf-8"))
            i += 1
            continue
        if pattern and ch == "*":
            out.append("*")
        elif pattern and ch == "$" and i == len(value) - 1:
            out.append("$")
        elif not pattern and ch == "*":
            out.append("%2A")
        elif not pattern and ch == "$":
            out.append("%24")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _octet_specificity(pattern: str) -> int:
    terminal = pattern.endswith("$")
    core = pattern[:-1] if terminal else pattern
    count = 0
    i = 0
    while i < len(core):
        if core[i] == "*":
            i += 1
            continue
        if core[i] == "%" and i + 2 < len(core) and core[i + 1] in _HEX and core[i + 2] in _HEX:
            count += 1
            i += 3
            continue
        count += 1
        i += 1
    return count


def _compile_pattern(pattern: str) -> re.Pattern[str]:
    terminal = pattern.endswith("$")
    core = pattern[:-1] if terminal else pattern
    pieces = [re.escape(piece) for piece in core.split("*")]
    expression = "^" + ".*".join(pieces)
    if terminal:
        expression += "$"
    return re.compile(expression)


@dataclass(frozen=True)
class Rule:
    allow: bool
    raw_pattern: str
    pattern: str
    specificity: int
    regex: re.Pattern[str]

    @classmethod
    def make(cls, allow: bool, raw_pattern: str) -> "Rule":
        normalized = _comparison_form(raw_pattern, pattern=True)
        return cls(
            allow=allow,
            raw_pattern=raw_pattern,
            pattern=normalized,
            specificity=_octet_specificity(normalized),
            regex=_compile_pattern(normalized),
        )

    def matches(self, target: str) -> bool:
        return bool(self.regex.search(target))


@dataclass
class Group:
    agents: List[str]
    rules: List[Rule]


class RobotsPolicy:
    def __init__(self, product_token: str, groups: Sequence[Group]):
        self.product_token = product_token
        self.groups = list(groups)
        token = product_token.lower()
        exact = [group for group in self.groups if any(agent.lower() == token for agent in group.agents)]
        if exact:
            selected = exact
            selected_kind = "exact"
        else:
            selected = [group for group in self.groups if any(agent == "*" for agent in group.agents)]
            selected_kind = "wildcard" if selected else "none"
        self.selected_kind = selected_kind
        self.rules: List[Rule] = []
        seen: set[Tuple[bool, str]] = set()
        for group in selected:
            for rule in group.rules:
                key = (rule.allow, rule.pattern)
                if key not in seen:
                    seen.add(key)
                    self.rules.append(rule)

    @classmethod
    def parse(cls, text: str, product_token: str) -> "RobotsPolicy":
        groups: List[Group] = []
        current_agents: List[str] = []
        current_rules: List[Rule] = []
        have_rule = False

        def flush() -> None:
            nonlocal current_agents, current_rules, have_rule
            if current_agents:
                groups.append(Group(list(current_agents), list(current_rules)))
            current_agents = []
            current_rules = []
            have_rule = False

        for raw_line in text.splitlines():
            line = _strip_comment(raw_line)
            if not line or ":" not in line:
                continue
            name, value = line.split(":", 1)
            name = name.strip().lower()
            value = value.strip()
            if name == "user-agent":
                if have_rule:
                    flush()
                if value:
                    current_agents.append(value.lower())
                continue
            if name in {"allow", "disallow"}:
                if not current_agents:
                    continue
                have_rule = True
                # RFC 9309 permits an empty pattern. It imposes no restriction,
                # so omitting it from the candidate rule set is equivalent.
                if not value:
                    continue
                if not value.startswith("/") and not value.startswith("*"):
                    # RFC's ABNF requires '/'; its examples also use leading '*'
                    # for suffix rules such as *.gif$. Other malformed records
                    # are ignored rather than guessed.
                    continue
                current_rules.append(Rule.make(name == "allow", value))
                continue
            # Other records, notably Sitemap, do not terminate the group.

        flush()
        return cls(product_token, groups)

    @staticmethod
    def target_for_url(url: str) -> str:
        parts = urllib.parse.urlsplit(url)
        value = parts.path or "/"
        if parts.query or "?" in url.split("#", 1)[0]:
            value += "?" + parts.query
        return _comparison_form(value, pattern=False)

    def can_fetch(self, url: str) -> bool:
        target = self.target_for_url(url)
        matches = [rule for rule in self.rules if rule.matches(target)]
        if not matches:
            return True
        best_specificity = max(rule.specificity for rule in matches)
        best = [rule for rule in matches if rule.specificity == best_specificity]
        # RFC 9309 recommends Allow when an Allow and Disallow are equivalent.
        return any(rule.allow for rule in best)

    def describe(self) -> Dict[str, object]:
        return {
            "product_token": self.product_token,
            "groups": len(self.groups),
            "selected_kind": self.selected_kind,
            "selected_rule_count": len(self.rules),
            "selected_rules": [
                {
                    "allow": rule.allow,
                    "raw_pattern": rule.raw_pattern,
                    "pattern": rule.pattern,
                    "specificity": rule.specificity,
                }
                for rule in self.rules
            ],
        }
