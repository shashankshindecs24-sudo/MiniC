"""
MiniC Semantic Analyzer + Symbol Table (Phase 3)

Walks the AST and checks:
  1. variables are declared before use           (undeclared variable)
  2. no redeclaration in the same scope          (redeclaration)
  3. block scoping with shadowing
  4. type rules for every operator
  5. assignment / initialisation type match
  6. if / while conditions are bool
  7. division / modulo by constant zero

It also fills the symbol table and annotates the AST:
  node.dtype  -> type of each expression
  node.symbol -> symbol-table entry of each variable use / declaration
"""
import sys
from dataclasses import dataclass
from lexer import Lexer
from parser import (Parser, Program, Block, VarDecl, Assign, Print, Read,
                    If, While, BinOp, UnaryOp, Num, Bool, Var, print_ast)

INT, BOOL, ERROR = "int", "bool", "error"
ARITH = {"+", "-", "*", "/", "%"}
REL   = {"<", ">", "<=", ">="}
EQ    = {"==", "!="}
LOGIC = {"&&", "||"}


# ======================================================================
#  SYMBOL TABLE
# ======================================================================
@dataclass
class Symbol:
    name: str        # name in the source program
    type: str        # 'int' or 'bool'
    scope: str       # 'global', 'block1', 'block2', ...
    line: int        # line of declaration
    uid: str         # unique name (x, x_1, ...) so shadowed variables stay distinct
    address: int     # memory slot number
    value: object = None   # initial value if it is a literal


class SymbolTable:
    """A stack of scopes. Each scope maps name -> Symbol."""

    def __init__(self):
        self.scopes = [{}]               # scopes[0] is the global scope
        self.scope_names = ["global"]
        self.all_symbols = []            # history (scopes disappear, this stays)
        self.used_uids = set()
        self.block_count = 0
        self.next_addr = 0

    def enter_scope(self):
        self.block_count += 1
        self.scopes.append({})
        self.scope_names.append(f"block{self.block_count}")

    def exit_scope(self):
        self.scopes.pop()
        self.scope_names.pop()

    def lookup(self, name):
        """Search from the innermost scope outwards."""
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def lookup_current(self, name):
        """Search only the current scope (used for redeclaration check)."""
        return self.scopes[-1].get(name)

    def declare(self, name, type_, line, value=None):
        uid, i = name, 0
        while uid in self.used_uids:
            i += 1
            uid = f"{name}_{i}"
        self.used_uids.add(uid)
        sym = Symbol(name, type_, self.scope_names[-1], line, uid,
                     self.next_addr, value)
        self.next_addr += 1
        self.scopes[-1][name] = sym
        self.all_symbols.append(sym)
        return sym

    def print_table(self):
        print(f"{'NAME':<10}{'UNIQUE':<10}{'TYPE':<7}{'SCOPE':<9}{'LINE':<6}{'ADDR':<6}VALUE")
        print("-" * 56)
        for s in self.all_symbols:
            val = "-" if s.value is None else str(s.value).lower()
            print(f"{s.name:<10}{s.uid:<10}{s.type:<7}{s.scope:<9}{s.line:<6}{s.address:<6}{val}")


# ======================================================================
#  SEMANTIC ERROR
# ======================================================================
@dataclass
class SemanticError:
    message: str
    line: int

    def __str__(self):
        return f"Semantic Error (line {self.line}): {self.message}"


def show(t):
    return "unknown" if t == ERROR else f"'{t}'"


# ======================================================================
#  ANALYZER
# ======================================================================
class SemanticAnalyzer:
    def __init__(self):
        self.table = SymbolTable()
        self.errors = []

    def error(self, msg, line):
        self.errors.append(SemanticError(msg, line))

    def analyze(self, program):
        for stmt in program.body:
            self.visit(stmt)
        self.errors.sort(key=lambda e: e.line)
        return self.errors

    def visit(self, node):
        return getattr(self, "visit_" + type(node).__name__)(node)

    def check_condition(self, kind, cond_type, line):
        if cond_type not in (BOOL, ERROR):
            self.error(f"condition of '{kind}' must be 'bool', found {show(cond_type)}", line)

    # ---- statements ---------------------------------------------------
    def visit_VarDecl(self, node):
        # The initializer is checked BEFORE the new name is declared,
        # so 'int x = x + 1;' does not see the x being declared.
        init_type = self.visit(node.init) if node.init is not None else None

        existing = self.table.lookup_current(node.name)
        if existing:
            self.error(f"redeclaration of variable '{node.name}' in the same scope "
                       f"(first declared on line {existing.line})", node.line)
            return
        value = node.init.value if isinstance(node.init, (Num, Bool)) else None
        node.symbol = self.table.declare(node.name, node.var_type, node.line, value)

        if init_type not in (None, ERROR) and init_type != node.var_type:
            self.error(f"cannot initialize '{node.var_type}' variable '{node.name}' "
                       f"with a value of type {show(init_type)}", node.line)

    def visit_Assign(self, node):
        expr_type = self.visit(node.expr)
        sym = self.table.lookup(node.name)
        if sym is None:
            self.error(f"undeclared variable '{node.name}'", node.line)
            return
        node.symbol = sym
        if expr_type != ERROR and expr_type != sym.type:
            self.error(f"type mismatch: cannot assign {show(expr_type)} to "
                       f"variable '{node.name}' of type '{sym.type}'", node.line)

    def visit_Print(self, node):
        self.visit(node.expr)

    def visit_Read(self, node):
        sym = self.table.lookup(node.name)
        if sym is None:
            self.error(f"undeclared variable '{node.name}'", node.line)
        elif sym.type != INT:
            self.error(f"read() supports only 'int' variables, "
                       f"'{node.name}' is '{sym.type}'", node.line)
        else:
            node.symbol = sym

    def visit_If(self, node):
        self.check_condition("if", self.visit(node.cond), node.line)
        self.visit(node.then_branch)
        if node.else_branch:
            self.visit(node.else_branch)

    def visit_While(self, node):
        self.check_condition("while", self.visit(node.cond), node.line)
        self.visit(node.body)

    def visit_Block(self, node):
        self.table.enter_scope()
        for stmt in node.stmts:
            self.visit(stmt)
        self.table.exit_scope()

    # ---- expressions (each returns its type and stores it in node.dtype)
    def visit_Num(self, node):
        node.dtype = INT
        return INT

    def visit_Bool(self, node):
        node.dtype = BOOL
        return BOOL

    def visit_Var(self, node):
        sym = self.table.lookup(node.name)
        if sym is None:
            self.error(f"undeclared variable '{node.name}'", node.line)
            node.dtype = ERROR
        else:
            node.symbol = sym
            node.dtype = sym.type
        return node.dtype

    def visit_UnaryOp(self, node):
        t = self.visit(node.operand)
        need, result = (INT, INT) if node.op == "-" else (BOOL, BOOL)
        if t not in (need, ERROR):
            self.error(f"operator '{node.op}' requires '{need}' operand, found {show(t)}",
                       node.line)
        node.dtype = result
        return result

    def visit_BinOp(self, node):
        lt = self.visit(node.left)
        rt = self.visit(node.right)
        op = node.op

        if op in ARITH or op in REL:
            need = INT
            result = INT if op in ARITH else BOOL
        elif op in LOGIC:
            need, result = BOOL, BOOL
        else:                                     # == and !=
            need, result = None, BOOL

        if need:
            if (lt not in (need, ERROR)) or (rt not in (need, ERROR)):
                self.error(f"operator '{op}' requires '{need}' operands, "
                           f"found {show(lt)} and {show(rt)}", node.line)
        elif lt != ERROR and rt != ERROR and lt != rt:
            self.error(f"operator '{op}' requires operands of the same type, "
                       f"found {show(lt)} and {show(rt)}", node.line)

        if op in ("/", "%") and isinstance(node.right, Num) and node.right.value == 0:
            what = "division" if op == "/" else "modulo"
            self.error(f"{what} by zero", node.line)

        node.dtype = result
        return result


# ======================================================================
#  RUN FROM COMMAND LINE:  py semantic.py <file>
# ======================================================================
if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: py semantic.py <source_file>")
        sys.exit(1)
    with open(sys.argv[1], encoding="utf-8") as f:
        source = f.read()

    tokens, lex_errors = Lexer(source).tokenize()
    if lex_errors:
        print("\n".join(str(e) for e in lex_errors))
        print(f"\n{len(lex_errors)} lexical error(s). Compilation stopped.")
        sys.exit(1)

    ast, syn_errors = Parser(tokens).parse()
    if syn_errors:
        print("\n".join(str(e) for e in syn_errors))
        print(f"\n{len(syn_errors)} syntax error(s). Compilation stopped.")
        sys.exit(1)

    analyzer = SemanticAnalyzer()
    sem_errors = analyzer.analyze(ast)
    if sem_errors:
        print("\n".join(str(e) for e in sem_errors))
        print(f"\n{len(sem_errors)} semantic error(s) found.")
        sys.exit(1)

    print("Semantic analysis successful.\n")
    print("Annotated AST (types added):\n")
    print_ast(ast)
    print("\nSymbol Table:\n")
    analyzer.table.print_table()
