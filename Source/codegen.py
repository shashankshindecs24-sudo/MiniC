"""
MiniC Target Code Generator (Phase 6)

Translates (optimized) three-address code into stack-machine instructions.

Instruction set
  PUSH n      push the constant n          (true = 1, false = 0)
  LOAD a      push the value stored at memory address a
  STORE a     pop the top of the stack into memory address a
  ADD SUB MUL DIV MOD     pop 2, push result       (DIV/MOD truncate toward 0)
  LT GT LE GE EQ NE       pop 2, push 1 (true) or 0 (false)
  AND OR      pop 2, push logical result
  NEG NOT     pop 1, push result
  JMP L       jump to label L
  JZ L        pop; jump to L if the value is 0 (false)
  PRINT       pop and print as an integer
  PRINTB      pop and print as true / false
  READ a      read an integer from the user into memory address a
  HALT        stop
"""
from dataclasses import dataclass
from tac import is_const

BIN_NAMES = {"+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV", "%": "MOD",
             "<": "LT", ">": "GT", "<=": "LE", ">=": "GE", "==": "EQ", "!=": "NE",
             "&&": "AND", "||": "OR"}
BOOL_RESULT_OPS = {"<", ">", "<=", ">=", "==", "!=", "&&", "||", "not"}


@dataclass
class AsmInstr:
    op: str
    arg: object = None
    comment: str = ""

    def __str__(self):
        if self.op == "LABEL":
            return f"{self.arg}:"
        text = f"    {self.op:<7}" + ("" if self.arg is None else str(self.arg))
        if self.comment:
            text = f"{text:<22}; {self.comment}"
        return text.rstrip()


class CodeGenerator:
    def __init__(self, symbol_table, temps):
        self.temps = set(temps)
        self.addr = {}                 # name -> memory address
        self.types = {}                # name -> 'int' / 'bool'
        for s in symbol_table.all_symbols:
            self.addr[s.uid] = s.address
            self.types[s.uid] = s.type
        self.next_addr = symbol_table.next_addr      # temporaries go after variables
        self.used = set()              # names actually referenced by the code

    # ---- helpers ------------------------------------------------------
    def address_of(self, name):
        if name not in self.addr:
            self.addr[name] = self.next_addr
            self.next_addr += 1
        self.used.add(name)
        return self.addr[name]

    def type_of(self, x):
        if is_const(x):
            return "bool" if x in ("true", "false") else "int"
        return self.types.get(x, "int")

    def infer_temp_types(self, tac):
        """Print needs to know whether a value is int or bool."""
        for ins in tac:
            if ins.result in self.temps and ins.result not in self.types:
                if ins.op == "=":
                    self.types[ins.result] = self.type_of(ins.arg1)
                elif ins.op in BOOL_RESULT_OPS:
                    self.types[ins.result] = "bool"
                else:
                    self.types[ins.result] = "int"

    @property
    def memory_size(self):
        return max(self.next_addr, 1)

    def memory_map(self):
        return sorted((self.addr[n], n, self.types.get(n, "int")) for n in self.used)

    # ---- translation --------------------------------------------------
    def generate(self, tac):
        self.infer_temp_types(tac)
        code = []

        def push(x):
            if is_const(x):
                code.append(AsmInstr("PUSH", 1 if x == "true" else 0 if x == "false" else int(x)))
            else:
                code.append(AsmInstr("LOAD", self.address_of(x), x))

        def store(name):
            code.append(AsmInstr("STORE", self.address_of(name), name))

        for ins in tac:
            op = ins.op
            if op == "label":
                code.append(AsmInstr("LABEL", ins.result))
            elif op == "goto":
                code.append(AsmInstr("JMP", ins.result))
            elif op == "ifFalse":
                push(ins.arg1)
                code.append(AsmInstr("JZ", ins.result))
            elif op == "print":
                push(ins.arg1)
                code.append(AsmInstr("PRINTB" if self.type_of(ins.arg1) == "bool" else "PRINT"))
            elif op == "read":
                code.append(AsmInstr("READ", self.address_of(ins.result), ins.result))
            elif op == "=":
                push(ins.arg1)
                store(ins.result)
            elif op in ("neg", "not"):
                push(ins.arg1)
                code.append(AsmInstr("NEG" if op == "neg" else "NOT"))
                store(ins.result)
            else:                                   # binary operator
                push(ins.arg1)
                push(ins.arg2)
                code.append(AsmInstr(BIN_NAMES[op]))
                store(ins.result)
        code.append(AsmInstr("HALT"))
        return code


def print_asm(code):
    for ins in code:
        print(ins)
