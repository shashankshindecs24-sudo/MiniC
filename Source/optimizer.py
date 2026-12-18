"""
MiniC Optimizer (Phase 5: Code Optimization)

Works on the three-address code. Techniques implemented:

  1. Constant folding            t1 = 20 * 2          ->  t1 = 40
  2. Constant propagation        a = 10 ; b = a + 5   ->  b = 10 + 5
  3. Copy propagation            y = x ; print y      ->  print x
  4. Algebraic simplification    x * 1, x + 0, x * 0, x && true ...
  5. Redundant temp elimination  t = a + b ; x = t    ->  x = a + b
  6. Constant branch folding     ifFalse true/false goto L
  7. Unreachable code removal    code after goto / never-jumped-to labels
  8. Dead code elimination       assignments to variables that are never read

Propagation is done per basic block: knowledge is thrown away at every
label, because control can arrive there from somewhere else (e.g. a loop).
The passes are repeated until nothing changes (fixed point).
"""
import copy
import sys
from collections import Counter
from lexer import Lexer
from parser import Parser
from semantic import SemanticAnalyzer
from tac import TACGenerator, Instr, BINARY_OPS, is_const, print_tac

DEFS = BINARY_OPS | {"=", "neg", "not"}      # instructions that define `result`

STAT_NAMES = {
    "constant_folding":         "Constant folding",
    "constant_propagation":     "Constant propagation",
    "copy_propagation":         "Copy propagation",
    "algebraic_simplification": "Algebraic simplification",
    "temp_elimination":         "Redundant temporary elimination",
    "branch_folding":           "Constant branch folding",
    "unreachable_code":         "Unreachable code / redundant jump removal",
    "dead_assignment":          "Dead code elimination (unused assignments)",
}


# ---- arithmetic helpers (C semantics: division truncates toward zero) -----
def c_div(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q

def c_mod(a, b):
    return a - b * c_div(a, b)

def to_py(x):
    if x == "true":  return True
    if x == "false": return False
    return int(x)

def to_str(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)

def fold_binary(op, a, b):
    """Evaluate `a op b` for constants; None if it must be left for run time."""
    l, r = to_py(a), to_py(b)
    if op in ("/", "%") and r == 0:
        return None
    table = {
        "+": lambda: l + r,  "-": lambda: l - r,  "*": lambda: l * r,
        "/": lambda: c_div(l, r),  "%": lambda: c_mod(l, r),
        "<": lambda: l < r,  ">": lambda: l > r,
        "<=": lambda: l <= r, ">=": lambda: l >= r,
        "==": lambda: l == r, "!=": lambda: l != r,
        "&&": lambda: l and r, "||": lambda: l or r,
    }
    return table[op]()

def algebraic(op, a, b):
    """Return a simpler operand for `a op b` when one side is an identity/zero."""
    ca, cb = is_const(a), is_const(b)
    if op == "+":
        if cb and b == "0": return a
        if ca and a == "0": return b
    elif op == "-":
        if cb and b == "0": return a
    elif op == "*":
        if cb and b == "1": return a
        if ca and a == "1": return b
        if (cb and b == "0") or (ca and a == "0"): return "0"
    elif op == "/":
        if cb and b == "1": return a
    elif op == "&&":
        if cb: return a if b == "true" else "false"
        if ca: return b if a == "true" else "false"
    elif op == "||":
        if cb: return "true" if b == "true" else a
        if ca: return "true" if a == "true" else b
    return None


class Optimizer:
    def __init__(self, temps):
        self.temps = set(temps)
        self.stats = Counter()

    # ==================================================================
    #  Pass 1: constant folding, constant/copy propagation, algebraic
    #          simplification, constant branch folding  (per basic block)
    # ==================================================================
    def propagate_and_fold(self, code):
        env, out = {}, []                 # env: name -> constant or variable

        def kill(name):
            env.pop(name, None)
            for k in [k for k, v in env.items() if v == name]:
                del env[k]

        for ins in code:
            ins = copy.copy(ins)

            if ins.op == "label":         # control may arrive from elsewhere
                env.clear()
                out.append(ins)
                continue

            # -- replace operands using what we know --
            for field in ("arg1", "arg2"):
                v = getattr(ins, field)
                if v is not None and v in env:
                    new = env[v]
                    setattr(ins, field, new)
                    self.stats["constant_propagation" if is_const(new)
                               else "copy_propagation"] += 1

            # -- fold / simplify --
            if ins.op in BINARY_OPS:
                if is_const(ins.arg1) and is_const(ins.arg2):
                    val = fold_binary(ins.op, ins.arg1, ins.arg2)
                    if val is not None:
                        ins = Instr("=", to_str(val), result=ins.result)
                        self.stats["constant_folding"] += 1
                else:
                    simpler = algebraic(ins.op, ins.arg1, ins.arg2)
                    if simpler is not None:
                        ins = Instr("=", simpler, result=ins.result)
                        self.stats["algebraic_simplification"] += 1
            elif ins.op in ("neg", "not") and is_const(ins.arg1):
                v = to_py(ins.arg1)
                ins = Instr("=", to_str(-v if ins.op == "neg" else (not v)),
                            result=ins.result)
                self.stats["constant_folding"] += 1
            elif ins.op == "ifFalse" and is_const(ins.arg1):
                self.stats["branch_folding"] += 1
                if ins.arg1 == "false":                   # always jumps
                    ins = Instr("goto", result=ins.result)
                else:                                     # never jumps
                    continue

            # -- update what we know --
            if ins.op in DEFS or ins.op == "read":
                kill(ins.result)
                if ins.op == "=":
                    if ins.arg1 == ins.result:            # x = x  (no effect)
                        self.stats["dead_assignment"] += 1
                        continue
                    if is_const(ins.arg1) or ins.arg1 not in self.temps:
                        env[ins.result] = ins.arg1
            out.append(ins)
        return out

    # ==================================================================
    #  Pass 2:  t = a + b ; x = t   ->   x = a + b   (t used only once)
    # ==================================================================
    def eliminate_temps(self, code):
        uses = Counter()
        for ins in code:
            for a in (ins.arg1, ins.arg2):
                if a is not None:
                    uses[a] += 1
        out, i = [], 0
        while i < len(code):
            ins = code[i]
            nxt = code[i + 1] if i + 1 < len(code) else None
            if (ins.op in DEFS and ins.result in self.temps
                    and nxt is not None and nxt.op == "="
                    and nxt.arg1 == ins.result and uses[ins.result] == 1
                    and nxt.result != ins.result):
                merged = copy.copy(ins)
                merged.result = nxt.result
                out.append(merged)
                self.stats["temp_elimination"] += 1
                i += 2
            else:
                out.append(ins)
                i += 1
        return out

    # ==================================================================
    #  Pass 3: unreachable code, redundant jumps/labels, dead assignments
    # ==================================================================
    def remove_dead(self, code):
        # --- unreachable instructions (walk the control-flow graph) ---
        label_at = {ins.result: k for k, ins in enumerate(code) if ins.op == "label"}
        seen, work = set(), [0] if code else []
        while work:
            k = work.pop()
            if k in seen or k >= len(code):
                continue
            seen.add(k)
            ins = code[k]
            if ins.op == "goto":
                work.append(label_at[ins.result])
            elif ins.op == "ifFalse":
                work.append(label_at[ins.result]); work.append(k + 1)
            else:
                work.append(k + 1)
        self.stats["unreachable_code"] += len(code) - len(seen)
        code = [ins for k, ins in enumerate(code) if k in seen]

        # --- 'goto L' directly followed by 'L:' ---
        out = []
        for k, ins in enumerate(code):
            if ins.op == "goto":
                j, hit = k + 1, False
                while j < len(code) and code[j].op == "label":
                    if code[j].result == ins.result:
                        hit = True
                    j += 1
                if hit:
                    self.stats["unreachable_code"] += 1
                    continue
            out.append(ins)
        code = out

        # --- labels nobody jumps to ---
        targets = {ins.result for ins in code if ins.op in ("goto", "ifFalse")}
        kept = [ins for ins in code if not (ins.op == "label" and ins.result not in targets)]
        self.stats["unreachable_code"] += len(code) - len(kept)
        code = kept

        # --- assignments to names that are never read ---
        used = set()
        for ins in code:
            for a in (ins.arg1, ins.arg2):
                if a is not None and not is_const(a):
                    used.add(a)
        kept = [ins for ins in code if not (ins.op in DEFS and ins.result not in used)]
        self.stats["dead_assignment"] += len(code) - len(kept)
        return kept

    # ==================================================================
    def optimize(self, code):
        code = copy.deepcopy(code)               # keep the original for comparison
        for _ in range(30):                      # repeat until nothing changes
            before = [str(i) for i in code]
            code = self.propagate_and_fold(code)
            code = self.eliminate_temps(code)
            code = self.remove_dead(code)
            if [str(i) for i in code] == before:
                break
        return code


def optimize(code, temps):
    opt = Optimizer(temps)
    return opt.optimize(code), opt.stats


def print_comparison(before, after, stats):
    print(f"TAC BEFORE optimization ({len(before)} instructions):\n")
    print_tac(before)
    print(f"\nTAC AFTER optimization ({len(after)} instructions):\n")
    print_tac(after)
    print("\nTechniques applied:")
    any_applied = False
    for key, name in STAT_NAMES.items():
        if stats[key]:
            print(f"  - {name}: {stats[key]}")
            any_applied = True
    if not any_applied:
        print("  (none - nothing to optimize in this program)")
    saved = len(before) - len(after)
    pct = 100 * saved / len(before) if before else 0
    print(f"\nInstructions: {len(before)} -> {len(after)}  ({saved} removed, {pct:.0f}% reduction)")


# ======================================================================
#  RUN FROM COMMAND LINE:  py optimizer.py <file>
# ======================================================================
if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: py optimizer.py <source_file>")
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
    tac = gen.generate(ast)
    optimized, stats = optimize(tac, gen.temps)
    print_comparison(tac, optimized, stats)
