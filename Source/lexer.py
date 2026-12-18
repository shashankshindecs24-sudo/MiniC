"""
MiniC Lexer (Phase 1: Lexical Analysis)

Reads source text and produces a list of tokens.
Invalid characters are collected as lexical errors instead of stopping,
so one run reports every lexical error in the program.
"""
import sys
from dataclasses import dataclass

KEYWORDS = {"int", "bool", "if", "else", "while", "print", "read", "true", "false"}
TWO_CHAR_OPS = {"<=", ">=", "==", "!=", "&&", "||"}
ONE_CHAR_OPS = set("+-*/%<>!=")
SEPARATORS = set("(){};")


@dataclass
class Token:
    type: str      # KEYWORD, IDENTIFIER, NUMBER, OPERATOR, SEPARATOR, EOF
    value: str
    line: int
    col: int


@dataclass
class LexicalError:
    message: str
    line: int
    col: int

    def __str__(self):
        return f"Lexical Error (line {self.line}, col {self.col}): {self.message}"


class Lexer:
    def __init__(self, source):
        self.src = source
        self.pos = 0
        self.line = 1
        self.col = 1
        self.tokens = []
        self.errors = []

    # --- helpers -------------------------------------------------------
    def peek(self, offset=0):
        i = self.pos + offset
        return self.src[i] if i < len(self.src) else ""

    def advance(self):
        ch = self.src[self.pos]
        self.pos += 1
        if ch == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def add(self, ttype, value, line, col):
        self.tokens.append(Token(ttype, value, line, col))

    # --- main loop -----------------------------------------------------
    def tokenize(self):
        while self.pos < len(self.src):
            ch = self.peek()
            line, col = self.line, self.col

            # whitespace
            if ch in " \t\r\n":
                self.advance()

            # single-line comment: // ... end of line
            elif ch == "/" and self.peek(1) == "/":
                while self.pos < len(self.src) and self.peek() != "\n":
                    self.advance()

            # identifier or keyword
            elif ch.isalpha() or ch == "_":
                start = self.pos
                while self.peek().isalnum() or self.peek() == "_":
                    self.advance()
                word = self.src[start:self.pos]
                ttype = "KEYWORD" if word in KEYWORDS else "IDENTIFIER"
                self.add(ttype, word, line, col)

            # number (and catch things like 3abc)
            elif ch.isdigit():
                start = self.pos
                while self.peek().isdigit():
                    self.advance()
                if self.peek().isalpha() or self.peek() == "_":
                    while self.peek().isalnum() or self.peek() == "_":
                        self.advance()
                    bad = self.src[start:self.pos]
                    self.errors.append(LexicalError(
                        f"invalid identifier or number '{bad}'", line, col))
                else:
                    self.add("NUMBER", self.src[start:self.pos], line, col)

            # two-character operators (checked before one-character ones)
            elif ch + self.peek(1) in TWO_CHAR_OPS:
                op = self.advance() + self.advance()
                self.add("OPERATOR", op, line, col)

            # one-character operators
            elif ch in ONE_CHAR_OPS:
                self.add("OPERATOR", self.advance(), line, col)

            # separators
            elif ch in SEPARATORS:
                self.add("SEPARATOR", self.advance(), line, col)

            # anything else is invalid
            else:
                self.advance()
                if ch in "&|":
                    msg = f"unexpected '{ch}' (did you mean '{ch}{ch}'?)"
                else:
                    msg = f"invalid character '{ch}'"
                self.errors.append(LexicalError(msg, line, col))

        self.add("EOF", "", self.line, self.col)
        return self.tokens, self.errors


def print_token_table(tokens):
    print(f"{'LINE':<6}{'COL':<6}{'TYPE':<12}VALUE")
    print("-" * 36)
    for t in tokens:
        if t.type != "EOF":
            print(f"{t.line:<6}{t.col:<6}{t.type:<12}{t.value}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python lexer.py <source_file>")
        sys.exit(1)
    with open(sys.argv[1], encoding="utf-8") as f:
        source = f.read()
    tokens, errors = Lexer(source).tokenize()
    print_token_table(tokens)
    if errors:
        print("\n" + "\n".join(str(e) for e in errors))
        print(f"\n{len(errors)} lexical error(s) found.")
    else:
        print("\nNo lexical errors.")
