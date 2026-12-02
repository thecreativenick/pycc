"""Tokenizer for the C subset pycc understands."""

from __future__ import annotations

from dataclasses import dataclass

KEYWORDS = {
    "int", "char", "void", "return", "if", "else", "while", "for", "do",
    "break", "continue", "sizeof",
}

# Longest first, so that "<<=" wins over "<<" and "<".
PUNCTUATORS = sorted(
    """<<= >>= ... -> ++ -- << >> <= >= == != && || += -= *= /= %= &= |= ^=
    + - * / % & | ^ ~ ! < > = ? : ; , ( ) { } [ ]""".split(),
    key=len,
    reverse=True,
)

ESCAPES = {"n": 10, "t": 9, "r": 13, "0": 0, "\\": 92, "'": 39, '"': 34, "a": 7, "b": 8,
           "f": 12, "v": 11}


class CompileError(Exception):
    def __init__(self, message: str, line: int = 0, col: int = 0):
        super().__init__(f"{line}:{col}: {message}" if line else message)
        self.line = line
        self.col = col


@dataclass(frozen=True)
class Token:
    kind: str  # "num", "ident", "kw", "punct", "eof"
    text: str
    line: int
    col: int
    value: int | None = None


def tokenize(src: str) -> list[Token]:
    tokens: list[Token] = []
    i, line, line_start = 0, 1, 0
    n = len(src)
    while i < n:
        c = src[i]
        col = i - line_start + 1
        if c == "\n":
            i += 1
            line += 1
            line_start = i
            continue
        if c in " \t\r\f\v":
            i += 1
            continue
        if src.startswith("//", i):
            while i < n and src[i] != "\n":
                i += 1
            continue
        if src.startswith("/*", i):
            end = src.find("*/", i + 2)
            if end < 0:
                raise CompileError("unterminated comment", line, col)
            line += src.count("\n", i, end)
            if "\n" in src[i:end]:
                line_start = src.rfind("\n", i, end) + 1
            i = end + 2
            continue
        if c.isdigit():
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            text = src[i:j]
            tokens.append(Token("num", text, line, col, _parse_int(text, line, col)))
            i = j
            continue
        if c.isalpha() or c == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            text = src[i:j]
            tokens.append(Token("kw" if text in KEYWORDS else "ident", text, line, col))
            i = j
            continue
        if c == "'":
            value, j = _char_literal(src, i, line, col)
            tokens.append(Token("num", src[i:j], line, col, value))
            i = j
            continue
        for p in PUNCTUATORS:
            if src.startswith(p, i):
                tokens.append(Token("punct", p, line, col))
                i += len(p)
                break
        else:
            raise CompileError(f"unexpected character {c!r}", line, col)
    tokens.append(Token("eof", "", line, i - line_start + 1))
    return tokens


def _parse_int(text: str, line: int, col: int) -> int:
    body = text.rstrip("uUlL")
    try:
        if body.lower().startswith("0x"):
            return int(body[2:], 16)
        if len(body) > 1 and body.startswith("0"):
            return int(body, 8)
        return int(body, 10)
    except ValueError:
        raise CompileError(f"invalid number {text!r}", line, col) from None


def _char_literal(src: str, i: int, line: int, col: int) -> tuple[int, int]:
    j = i + 1
    if j >= len(src) or src[j] in "'\n":
        raise CompileError("empty character literal", line, col)
    if src[j] == "\\":
        j += 1
        if j >= len(src):
            raise CompileError("unterminated character literal", line, col)
        e = src[j]
        if e == "x":
            k = j + 1
            while k < len(src) and src[k] in "0123456789abcdefABCDEF":
                k += 1
            if k == j + 1:
                raise CompileError("\\x used with no following hex digits", line, col)
            value = int(src[j + 1:k], 16) & 0xFF
            j = k
        elif e in "01234567":
            k = j
            while k < len(src) and k < j + 3 and src[k] in "01234567":
                k += 1
            value = int(src[j:k], 8) & 0xFF
            j = k
        elif e in ESCAPES:
            value = ESCAPES[e]
            j += 1
        else:
            raise CompileError(f"unknown escape sequence \\{e}", line, col)
    else:
        value = ord(src[j])
        j += 1
    if j >= len(src) or src[j] != "'":
        raise CompileError("unterminated character literal", line, col)
    # Plain char is signed on x86-64.
    if value >= 128:
        value -= 256
    return value, j + 1
