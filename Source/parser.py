"""
MiniC Parser (Phase 2: Syntax Analysis)

Hand-written recursive descent parser: one method per grammar rule.
Builds an Abstract Syntax Tree (AST) and reports syntax errors.
After an error it "synchronizes" (skips to the next statement) so that
several syntax errors can be reported in one run (panic-mode recovery).
"""
import sys
from dataclasses import dataclass
from lexer import Lexer


# ======================================================================
#  AST NODES
# ======================================================================
class Node:
    line = 0
    dtype = None     # expression type ('int'/'bool'), filled in by semantic analysis
    symbol = None    # Symbol-table entry, filled in by semantic analysis
    def label(self):    return type(self).__name__
    def children(self): return []


@dataclass
class Program(Node):
    body: list
    def children(self): return self.body

@dataclass
class Block(Node):
    stmts: list
    line: int = 0
    def children(self): return self.stmts

@dataclass
class VarDecl(Node):
    var_type: str
    name: str
    init: object = None
    line: int = 0
    def label(self):    return f"VarDecl {self.var_type} {self.name}"
    def children(self): return [self.init] if self.init else []

@dataclass
class Assign(Node):
    name: str
    expr: object
    line: int = 0
    def label(self):    return f"Assign {self.name}"
    def children(self): return [self.expr]

@dataclass
class Print(Node):
    expr: object
    line: int = 0
    def children(self): return [self.expr]

@dataclass
class Read(Node):
    name: str
    line: int = 0
    def label(self): return f"Read {self.name}"

@dataclass
class If(Node):
    cond: object
    then_branch: object
    else_branch: object = None
    line: int = 0
    def children(self):
        kids = [self.cond, self.then_branch]
        if self.else_branch: kids.append(self.else_branch)
        return kids

@dataclass
class While(Node):
    cond: object
    body: object
    line: int = 0
    def children(self): return [self.cond, self.body]

@dataclass
class BinOp(Node):
    op: str
    left: object
    right: object
    line: int = 0
    def label(self):    return f"BinOp {self.op}"
    def children(self): return [self.left, self.right]

@dataclass
class UnaryOp(Node):
    op: str
    operand: object
    line: int = 0
    def label(self):    return f"UnaryOp {self.op}"
    def children(self): return [self.operand]

@dataclass
class Num(Node):
    value: int
    line: int = 0
    def label(self): return f"Num {self.value}"

@dataclass
class Bool(Node):
    value: bool
    line: int = 0
    def label(self): return f"Bool {str(self.value).lower()}"

@dataclass
class Var(Node):
    name: str
    line: int = 0
    def label(self): return f"Var {self.name}"


# ======================================================================
#  SYNTAX ERROR
# ======================================================================
class ParseError(Exception):
    def __init__(self, message, line, col):
        super().__init__(message)
        self.message, self.line, self.col = message, line, col

    def __str__(self):
        return f"Syntax Error (line {self.line}, col {self.col}): {self.message}"


STMT_START = {"int", "bool", "if", "while", "print", "read", "{"}


# ======================================================================
#  PARSER
# ======================================================================
class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.errors = []

    # ---- token helpers ------------------------------------------------
    def peek(self):
        return self.tokens[self.pos]

    def at_end(self):
        return self.peek().type == "EOF"

    def advance(self):
        tok = self.tokens[self.pos]
        if not self.at_end():
            self.pos += 1
        return tok

    def check(self, value):
        """Is the current token the keyword/operator/separator `value`?"""
        t = self.peek()
        return t.type in ("KEYWORD", "OPERATOR", "SEPARATOR") and t.value == value

    def match(self, value):
        if self.check(value):
            self.advance()
            return True
        return False

    def describe(self, tok):
        return "end of file" if tok.type == "EOF" else f"'{tok.value}'"

    def expect(self, value, context):
        if self.check(value):
            return self.advance()
        found = self.describe(self.peek())
        # report just after the previous token (where the symbol was missing)
        if self.pos > 0:
            prev = self.tokens[self.pos - 1]
            line, col = prev.line, prev.col + len(prev.value)
        else:
            line, col = self.peek().line, self.peek().col
        raise ParseError(f"expected '{value}' {context}, found {found}", line, col)

    def expect_ident(self, context):
        t = self.peek()
        if t.type == "IDENTIFIER":
            return self.advance()
        raise ParseError(
            f"expected identifier {context}, found {self.describe(t)}", t.line, t.col)

    # ---- error recovery -----------------------------------------------
    def synchronize(self):
        """Skip tokens until a likely statement boundary."""
        while not self.at_end():
            if self.tokens[self.pos - 1].value == ";":
                return
            if self.peek().value in STMT_START or self.check("}"):
                return
            self.advance()

    def parse_item_safely(self):
        """Parse one declaration/statement; on error record it and recover."""
        start = self.pos
        try:
            return self.declaration_or_statement()
        except ParseError as e:
            self.errors.append(e)
            if self.pos == start:      # guarantee progress (avoid infinite loop)
                self.advance()
            self.synchronize()
            return None

    # ---- grammar rules ------------------------------------------------
    # program -> { declaration | statement } EOF
    def parse(self):
        body = []
        while not self.at_end():
            try:
                item = self.parse_item_safely()
            except ParseError as e:      # not reached normally; safety net
                self.errors.append(e)
                break
            if item:
                body.append(item)
        return Program(body), self.errors

    def declaration_or_statement(self):
        if self.check("int") or self.check("bool"):
            return self.declaration()
        return self.statement()

    # declaration -> type IDENT [ "=" expr ] ";"
    def declaration(self):
        type_tok = self.advance()
        name_tok = self.expect_ident("after type")
        init = self.expression() if self.match("=") else None
        self.expect(";", "after declaration")
        return VarDecl(type_tok.value, name_tok.value, init, type_tok.line)

    # statement -> assignment ";" | print | read | if | while | block
    def statement(self):
        t = self.peek()

        if t.type == "IDENTIFIER":                       # assignment
            self.advance()
            self.expect("=", f"after '{t.value}'")
            value = self.expression()
            self.expect(";", "after assignment")
            return Assign(t.value, value, t.line)

        if self.check("print"):
            self.advance()
            self.expect("(", "after 'print'")
            e = self.expression()
            self.expect(")", "after expression")
            self.expect(";", "after print statement")
            return Print(e, t.line)

        if self.check("read"):
            self.advance()
            self.expect("(", "after 'read'")
            name = self.expect_ident("inside read()")
            self.expect(")", "after identifier")
            self.expect(";", "after read statement")
            return Read(name.value, t.line)

        if self.check("if"):
            self.advance()
            self.expect("(", "after 'if'")
            cond = self.expression()
            self.expect(")", "after condition")
            then_b = self.statement()
            else_b = self.statement() if self.match("else") else None
            return If(cond, then_b, else_b, t.line)

        if self.check("while"):
            self.advance()
            self.expect("(", "after 'while'")
            cond = self.expression()
            self.expect(")", "after condition")
            return While(cond, self.statement(), t.line)

        if self.check("{"):
            return self.block()

        raise ParseError(f"expected a statement, found {self.describe(t)}", t.line, t.col)

    # block -> "{" { declaration | statement } "}"
    def block(self):
        open_tok = self.advance()
        stmts = []
        while not self.check("}") and not self.at_end():
            item = self.parse_item_safely()
            if item:
                stmts.append(item)
        self.expect("}", "to close the block")
        return Block(stmts, open_tok.line)

    # ---- expressions (one level per precedence, lowest first) ---------
    def binary_level(self, next_rule, ops):
        left = next_rule()
        while self.peek().type == "OPERATOR" and self.peek().value in ops:
            op = self.advance()
            right = next_rule()
            left = BinOp(op.value, left, right, op.line)
        return left

    def expression(self):  return self.or_expr()
    def or_expr(self):     return self.binary_level(self.and_expr,   ("||",))
    def and_expr(self):    return self.binary_level(self.equality,   ("&&",))
    def equality(self):    return self.binary_level(self.relational, ("==", "!="))
    def relational(self):  return self.binary_level(self.additive,   ("<", ">", "<=", ">="))
    def additive(self):    return self.binary_level(self.term,       ("+", "-"))
    def term(self):        return self.binary_level(self.unary,      ("*", "/", "%"))

    # unary -> ("-" | "!") unary | primary
    def unary(self):
        if self.check("-") or self.check("!"):
            op = self.advance()
            return UnaryOp(op.value, self.unary(), op.line)
        return self.primary()

    # primary -> NUMBER | "true" | "false" | IDENT | "(" expr ")"
    def primary(self):
        t = self.peek()
        if t.type == "NUMBER":
            self.advance();  return Num(int(t.value), t.line)
        if self.check("true"):
            self.advance();  return Bool(True, t.line)
        if self.check("false"):
            self.advance();  return Bool(False, t.line)
        if t.type == "IDENTIFIER":
            self.advance();  return Var(t.value, t.line)
        if self.check("("):
            self.advance()
            e = self.expression()
            self.expect(")", "after expression")
            return e
        raise ParseError(f"expected an expression, found {self.describe(t)}", t.line, t.col)


# ======================================================================
#  AST PRINTING
# ======================================================================
def node_text(node):
    text = node.label()
    if node.dtype:                      # shown only after semantic analysis
        text += f"   : {node.dtype}"
    return text


def format_ast(node, prefix="", is_last=True, is_root=True):
    lines = []
    if is_root:
        lines.append(node_text(node))
        child_prefix = ""
    else:
        lines.append(prefix + ("+-- " if is_last else "|-- ") + node_text(node))
        child_prefix = prefix + ("    " if is_last else "|   ")
    kids = node.children()
    for i, kid in enumerate(kids):
        lines += format_ast(kid, child_prefix, i == len(kids) - 1, False)
    return lines


def print_ast(root):
    print("\n".join(format_ast(root)))


# ======================================================================
#  RUN FROM COMMAND LINE:  py parser.py <file>
# ======================================================================
if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: py parser.py <source_file>")
        sys.exit(1)
    with open(sys.argv[1], encoding="utf-8") as f:
        source = f.read()

    tokens, lex_errors = Lexer(source).tokenize()
    if lex_errors:
        print("\n".join(str(e) for e in lex_errors))
        print(f"\n{len(lex_errors)} lexical error(s). Parsing skipped.")
        sys.exit(1)

    ast, syn_errors = Parser(tokens).parse()
    if syn_errors:
        print("\n".join(str(e) for e in syn_errors))
        print(f"\n{len(syn_errors)} syntax error(s) found.")
        sys.exit(1)

    print("Parsing successful. AST:\n")
    print_ast(ast)
