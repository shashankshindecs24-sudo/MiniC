"""
MiniC Compiler - main driver. Runs the complete pipeline:

  Source -> Lexer -> Parser (AST) -> Semantic analysis + Symbol table
         -> TAC -> Optimizer -> Target code -> Virtual machine

Usage:
  py main.py <file.mc>                 compile and run (asks for input if needed)
  py main.py <file.mc> --inputs 5 3    supply values for read() statements
  py main.py <file.mc> --no-run        show all phases but do not execute
  py main.py <file.mc> --trace         also show the VM executing step by step
  py main.py <file.mc> --save          also save the report in the Outputs folder
"""
import argparse
import contextlib
import io
import os
import sys

from lexer import Lexer, print_token_table
from parser import Parser, print_ast
from semantic import SemanticAnalyzer
from tac import TACGenerator, print_tac
from optimizer import optimize, print_comparison
from codegen import CodeGenerator, print_asm
from vm import VM, VMError


def banner(title):
    print("\n" + "=" * 62)
    print(title)
    print("=" * 62 + "\n")


def compile_stages(source):
    """Run all compile phases, printing each. Returns (asm, codegen) or None."""
    # ---- Phase 1 ----
    banner("PHASE 1: LEXICAL ANALYSIS - token table")
    tokens, lex_errors = Lexer(source).tokenize()
    print_token_table(tokens)
    if lex_errors:
        print()
        print("\n".join(str(e) for e in lex_errors))
        print(f"\n{len(lex_errors)} lexical error(s). Compilation failed.")
        return None

    # ---- Phase 2 ----
    banner("PHASE 2: SYNTAX ANALYSIS - abstract syntax tree")
    ast, syn_errors = Parser(tokens).parse()
    if syn_errors:
        print("\n".join(str(e) for e in syn_errors))
        print(f"\n{len(syn_errors)} syntax error(s). Compilation failed.")
        return None
    print_ast(ast)

    # ---- Phase 3 ----
    banner("PHASE 3: SEMANTIC ANALYSIS - checks, typed AST, symbol table")
    analyzer = SemanticAnalyzer()
    sem_errors = analyzer.analyze(ast)
    if sem_errors:
        print("\n".join(str(e) for e in sem_errors))
        print(f"\n{len(sem_errors)} semantic error(s). Compilation failed.")
        return None
    print("Semantic checks passed. Typed AST:\n")
    print_ast(ast)
    print("\nSymbol table:\n")
    analyzer.table.print_table()

    # ---- Phase 4 ----
    banner("PHASE 4: INTERMEDIATE CODE - three-address code")
    gen = TACGenerator(analyzer.table)
    tac = gen.generate(ast)
    print_tac(tac)

    # ---- Phase 5 ----
    banner("PHASE 5: CODE OPTIMIZATION - before / after")
    optimized, stats = optimize(tac, gen.temps)
    print_comparison(tac, optimized, stats)

    # ---- Phase 6 ----
    banner("PHASE 6: TARGET CODE - stack machine")
    cg = CodeGenerator(analyzer.table, gen.temps)
    asm = cg.generate(optimized)
    print_asm(asm)
    print("\nMemory map (address -> name):")
    if not cg.memory_map():
        print("  (no memory needed - everything was computed at compile time)")
    for addr, name, typ in cg.memory_map():
        print(f"  [{addr}] {name} ({typ})")
    return asm, cg


def main():
    ap = argparse.ArgumentParser(description="MiniC compiler")
    ap.add_argument("file")
    ap.add_argument("--inputs", nargs="*", type=int, help="values for read() statements")
    ap.add_argument("--no-run", action="store_true", help="do not execute the program")
    ap.add_argument("--trace", action="store_true", help="trace VM execution")
    ap.add_argument("--save", action="store_true", help="save report to the Outputs folder")
    args = ap.parse_args()

    with open(args.file, encoding="utf-8") as f:
        source = f.read()

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        result = compile_stages(source)
    report = buf.getvalue()
    print(report, end="")

    exec_text = ""
    status = 0
    if result is None:
        status = 1
    elif not args.no_run:
        asm, cg = result
        banner("EXECUTION - program output")
        vm = VM(asm, cg.memory_size, inputs=args.inputs, trace=args.trace)
        try:
            output = vm.run()
            exec_text = "\n".join(output)
        except VMError as e:
            print(f"\n{e}")
            exec_text = f"{e}"
            status = 1

    if args.save:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        folder = next((os.path.join(root, d) for d in ("Outputs", "outputs")
                       if os.path.isdir(os.path.join(root, d))), os.path.join(root, "Outputs"))
        os.makedirs(folder, exist_ok=True)
        stem = os.path.splitext(os.path.basename(args.file))[0]
        path = os.path.join(folder, f"{stem}_output.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(report)
            if exec_text:
                f.write("\n" + "=" * 62 + "\nEXECUTION - program output\n" + "=" * 62 + "\n\n" + exec_text + "\n")
        print(f"\n[saved report to {path}]")
    sys.exit(status)


if __name__ == "__main__":
    main()
