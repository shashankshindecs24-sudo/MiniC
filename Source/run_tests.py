"""
MiniC automated test runner.

Runs every test program through the real compiler (main.py), compares the
actual result with the expected result, and prints a PASS/FAIL table.
Also checks that the OPTIMIZED program behaves exactly like the UNOPTIMIZED one.

Usage:   py run_tests.py
Output:  Outputs/test_results.txt, Outputs/test_results.csv,
         Outputs/optimization_results.csv   (open the .csv files in Excel)
"""
import contextlib
import csv
import io
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MAIN = os.path.join(HERE, "main.py")


def find_dir(*names):
    for n in names:
        p = os.path.join(ROOT, n)
        if os.path.isdir(p):
            return p
    return os.path.join(ROOT, names[0])


TEST_DIR = find_dir("Testcases", "testcases")
OUT_DIR = find_dir("Outputs", "outputs")

# ----------------------------------------------------------------------
#  EXPECTED RESULTS  (worked out by hand from the program text)
# ----------------------------------------------------------------------
VALID = [
    # file,        input values, expected program output (one item per printed line)
    ("valid1.mc", [],  ["15"]),                       # 1+2+3+4+5
    ("valid2.mc", [],  ["10"]),                       # b=50, so (b>50 && ...) is false -> prints a
    ("valid3.mc", [4], ["2", "1", "4"]),              # inner x=2, outer x=1, 4 is even
    ("valid3.mc", [7], ["2", "1", "0"]),              # 7 is odd
    ("valid4.mc", [],  ["50"]),                       # 10 + 20*2
    ("valid5.mc", [5], ["120"]),                      # 5!
    ("valid5.mc", [0], ["0"]),                        # n=0 -> else branch prints zero
    ("valid6.mc", [],  ["14", "20", "2", "-3", "-1", "5",
                        "true", "true", "true", "false", "true"]),
]
INVALID = [
    # file, kind, number of errors, messages that must appear
    ("lex_error1.mc", "lexical", 3,
     ["line 1, col 11): invalid character '@'", "invalid identifier or number '3abc'",
      "unexpected '&'"]),
    ("syntax_error1.mc", "syntax", 4,
     ["expected an expression, found ';'", "expected ';' after declaration",
      "expected ')' after condition", "expected '(' after 'while'"]),
    ("semantic_error1.mc", "semantic", 9,
     ["redeclaration of variable 'x'", "undeclared variable 'y'",
      "cannot initialize 'bool' variable 'flag'", "cannot assign 'bool' to variable 'x'",
      "condition of 'if' must be 'bool'", "division by zero",
      "operator '&&' requires 'bool'", "operator '+' requires 'int'",
      "undeclared variable 'inner'"]),
]
RUNTIME = [
    ("runtime_error1.mc", [], ["runtime error: division by zero"]),
]


# ----------------------------------------------------------------------
def run_main(filename, inputs):
    cmd = [sys.executable, MAIN, os.path.join(TEST_DIR, filename)]
    if inputs:
        cmd += ["--inputs"] + [str(i) for i in inputs]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       stdin=subprocess.DEVNULL, timeout=60, env=env)
    return p.stdout, p.returncode


def program_output(stdout):
    parts = stdout.split("EXECUTION - program output")
    if len(parts) < 2:
        return None
    lines = [l for l in parts[1].strip().splitlines() if l.strip()]
    if lines and set(lines[0]) == {"="}:
        lines = lines[1:]
    return [l.strip() for l in lines]


def fmt_inputs(inputs):
    return ", ".join(map(str, inputs)) if inputs else "-"


def collect_tests():
    rows = []        # (id, file, type, input, expected, actual, status)
    n = 0
    for fname, inputs, expected in VALID + RUNTIME:
        n += 1
        out, code = run_main(fname, inputs)
        actual = program_output(out)
        is_rt = (fname, inputs, expected) in RUNTIME
        ok = actual == expected and (code == 1 if is_rt else code == 0)
        rows.append((f"T{n:02d}", fname, "runtime error" if is_rt else "valid",
                     fmt_inputs(inputs), " | ".join(expected),
                     " | ".join(actual) if actual is not None else "(did not run)",
                     "PASS" if ok else "FAIL"))
    for fname, kind, count, must_have in INVALID:
        n += 1
        out, code = run_main(fname, [])
        m = re.search(r"(\d+) (lexical|syntax|semantic) error\(s\)", out)
        actual = f"{m.group(1)} {m.group(2)} error(s)" if m else "no error reported"
        ok = (code == 1 and m is not None and m.group(2) == kind and int(m.group(1)) == count
              and all(s in out for s in must_have))
        rows.append((f"T{n:02d}", fname, f"invalid ({kind})", "-",
                     f"{count} {kind} error(s), with expected messages", actual,
                     "PASS" if ok else "FAIL"))
    return rows


# ----------------------------------------------------------------------
#  OPTIMIZER EQUIVALENCE: optimized program must behave like the unoptimized one
# ----------------------------------------------------------------------
def compile_asm(source, optimized):
    from lexer import Lexer
    from parser import Parser
    from semantic import SemanticAnalyzer
    from tac import TACGenerator
    from optimizer import optimize
    from codegen import CodeGenerator
    tokens, _ = Lexer(source).tokenize()
    ast, _ = Parser(tokens).parse()
    an = SemanticAnalyzer()
    an.analyze(ast)
    gen = TACGenerator(an.table)
    tac = gen.generate(ast)
    code = optimize(tac, gen.temps)[0] if optimized else tac
    cg = CodeGenerator(an.table, gen.temps)
    return cg.generate(code), cg, len(code)


def run_asm(asm, cg, inputs):
    from vm import VM, VMError
    vm = VM(asm, cg.memory_size, inputs=inputs)
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            return vm.run()
        except VMError as e:
            return [str(e)]


def collect_optimization_tests():
    rows = []
    for fname, inputs, expected in VALID + RUNTIME:
        with open(os.path.join(TEST_DIR, fname), encoding="utf-8") as f:
            src = f.read()
        a0, cg0, tac0 = compile_asm(src, optimized=False)
        a1, cg1, tac1 = compile_asm(src, optimized=True)
        o0, o1 = run_asm(a0, cg0, inputs), run_asm(a1, cg1, inputs)
        rows.append((fname, fmt_inputs(inputs), " | ".join(o0), " | ".join(o1),
                     f"{tac0} -> {tac1}", f"{len(a0)} -> {len(a1)}",
                     "PASS" if o0 == o1 else "FAIL"))
    return rows


# ----------------------------------------------------------------------
def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main():
    lines = []

    def out(s=""):
        print(s)
        lines.append(s)

    tests = collect_tests()
    out("=" * 100)
    out("FUNCTIONAL TESTS")
    out("=" * 100)
    for r in tests:
        out(f"{r[0]}  {r[1]:<20} {r[2]:<18} input: {r[3]:<6} [{r[6]}]")
        out(f"      expected: {r[4]}")
        out(f"      actual  : {r[5]}")
    passed = sum(r[6] == "PASS" for r in tests)
    out(f"\nResult: {passed}/{len(tests)} tests passed")

    opt = collect_optimization_tests()
    out("\n" + "=" * 100)
    out("OPTIMIZER CORRECTNESS: unoptimized vs optimized program output")
    out("=" * 100)
    out(f"{'FILE':<20}{'INPUT':<8}{'TAC INSTR':<12}{'TARGET INSTR':<14}{'SAME OUTPUT'}")
    for r in opt:
        out(f"{r[0]:<20}{r[1]:<8}{r[4]:<12}{r[5]:<14}{r[6]}")
    opt_passed = sum(r[6] == "PASS" for r in opt)
    out(f"\nResult: {opt_passed}/{len(opt)} optimized programs behave identically")

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "test_results.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    write_csv(os.path.join(OUT_DIR, "test_results.csv"),
              ["ID", "Test file", "Type", "Input", "Expected", "Actual", "Status"], tests)
    write_csv(os.path.join(OUT_DIR, "optimization_results.csv"),
              ["Test file", "Input", "Output (unoptimized)", "Output (optimized)",
               "TAC instructions", "Target instructions", "Status"], opt)
    print(f"\n[saved results to {OUT_DIR}]")
    sys.exit(0 if passed == len(tests) and opt_passed == len(opt) else 1)


if __name__ == "__main__":
    main()
