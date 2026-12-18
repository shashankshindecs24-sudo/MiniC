"""
MiniC Three-Address Code Generator (Phase 4: Intermediate Code)

Walks the type-checked AST and emits TAC: simple instructions with at most
one operator and three addresses, e.g.   t1 = a + b

Instruction forms used
    t1 = a + b          binary operation  (+ - * / % < > <= >= == != && ||)
    t1 = - a            unary minus       (op 'neg')
    t1 = ! a            logical not       (op 'not')
    a = t1              copy
    print a             output
    read a              input
    L1:                 label
    goto L1             unconditional jump
    ifFalse t1 goto L2  jump if the condition is false

Constants are written as 10, -3, true, false.
Variables use the unique names from the symbol table (x, x_1, ...).
Temporaries are t1, t2, ... (the generator remembers which names are temps).
"""
import sys
from dataclasses import dataclass
from lexer import Lexer
from parser import (Parser, Program, Block, VarDecl, Assign, Print, Read,
                    If, While, BinOp, UnaryOp, Num, Bool, Var)
from semantic import SemanticAnalyzer

BINARY_OPS = {"+", "-", "*", "/", "%", "<", ">", "<=", ">=", "==", "!=", "&&", "||"}


def is_const(x):
    """True for operands like 10, -3, true, false."""
    return x is not None and (x in ("true", "false") or x.lstrip("-").isdigit())


@dataclass
class Instr:
    op: str
    arg1: str = None
    arg2: str = None
    result: str = None

    def __str__(self):
        op = self.op
        if op == "label":   return f"{self.result}:"
        if op == "goto":    return f"    goto {self.result}"
        if op == "ifFalse": return f"    ifFalse {self.arg1} goto {self.result}"
        if op == "print":   return f"    print {self.arg1}"
        if op == "read":    return f"    read {self.result}"
        if op == "=":       return f"    {self.result} = {self.arg1}"
        if op == "neg":     return f"    {self.result} = - {self.arg1}"
        if op == "not":     return f"    {self.result} = ! {self.arg1}"
        return f"    {self.result} = {self.arg1} {op} {self.arg2}"


class TACGenerator:
    def __init__(self, symbol_table):
        self.code = []
        self.temps = set()
        self.reserved = set(symbol_table.used_uids)   # user names a temp must avoid
        self.temp_count = 0
        self.label_count = 0

    # ---- helpers ------------------------------------------------------
    def new_temp(self):
        while True:
            self.temp_count += 1
            name = f"t{self.temp_count}"
            if name not in self.reserved:
                self.temps.add(name)
                return name

    def new_label(self):
        self.label_count += 1
        return f"L{self.label_count}"

    def emit(self, op, arg1=None, arg2=None, result=None):
        self.code.append(Instr(op, arg1, arg2, result))

    def generate(self, program):
        for stmt in program.body:
            self.gen(stmt)
        return self.code

    def gen(self, node):
        return getattr(self, "gen_" + type(node).__name__)(node)

    # ---- statements ---------------------------------------------------
    def gen_VarDecl(self, node):
        if node.init is not None:
            place = self.gen(node.init)
        else:                                   # no initializer: default value
            place = "0" if node.var_type == "int" else "false"
        self.emit("=", place, result=node.symbol.uid)

    def gen_Assign(self, node):
        place = self.gen(node.expr)
        self.emit("=", place, result=node.symbol.uid)

    def gen_Print(self, node):
        self.emit("print", self.gen(node.expr))

    def gen_Read(self, node):
        self.emit("read", result=node.symbol.uid)

    def gen_Block(self, node):
        for stmt in node.stmts:
            self.gen(stmt)

    def gen_If(self, node):
        cond = self.gen(node.cond)
        if node.else_branch is None:
            l_end = self.new_label()
            self.emit("ifFalse", cond, result=l_end)
            self.gen(node.then_branch)
            self.emit("label", result=l_end)
        else:
            l_else, l_end = self.new_label(), self.new_label()
            self.emit("ifFalse", cond, result=l_else)
            self.gen(node.then_branch)
            self.emit("goto", result=l_end)
            self.emit("label", result=l_else)
            self.gen(node.else_branch)
            self.emit("label", result=l_end)

    def gen_While(self, node):
        l_start, l_end = self.new_label(), self.new_label()
        self.emit("label", result=l_start)
        cond = self.gen(node.cond)              # re-evaluated on every iteration
        self.emit("ifFalse", cond, result=l_end)
        self.gen(node.body)
        self.emit("goto", result=l_start)
        self.emit("label", result=l_end)

    # ---- expressions: each returns the operand holding its value ------
    def gen_Num(self, node):  return str(node.value)
    def gen_Bool(self, node): return "true" if node.value else "false"
    def gen_Var(self, node):  return node.symbol.uid

    def gen_UnaryOp(self, node):
        a = self.gen(node.operand)
        t = self.new_temp()
        self.emit("neg" if node.op == "-" else "not", a, result=t)
        return t

    def gen_BinOp(self, node):
        left = self.gen(node.left)
        right = self.gen(node.right)
        t = self.new_temp()
        self.emit(node.op, left, right, t)
        return t


def print_tac(code):
    for ins in code:
        print(ins)


# ======================================================================
#  RUN FROM COMMAND LINE:  py tac.py <file>
# ======================================================================
if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: py tac.py <source_file>")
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
        print(f"\n{len(sem_errors)} semantic error(s). Compilation stopped.")
        sys.exit(1)

    gen = TACGenerator(analyzer.table)
    code = gen.generate(ast)
    print("Three-Address Code:\n")
    print_tac(code)
    print(f"\n({len(code)} instructions)")
