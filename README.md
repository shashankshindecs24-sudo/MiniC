# MiniC Compiler

A complete mini compiler for a small C-like language, written in Python.
It takes a MiniC source program through every compiler phase and runs the result on a stack-machine virtual machine.

**Course:** Compiler Design (23CS5PECPD), Alternative Assessment - Mini Project
**College:** B.M.S. College of Engineering, Department of Computer Science
**Team:** `<Name 1 (USN)>`, `<Name 2 (USN)>`
**Faculty:** Dr. Shashikala

## Compiler pipeline

```
Source -> Lexer -> Parser (AST) -> Semantic analysis + Symbol table
       -> Three-address code (TAC) -> Optimizer -> Stack-machine code -> Virtual machine
```

| Phase | File | What it does |
|---|---|---|
| 1. Lexical analysis | `source/lexer.py` | Tokens with line/column; reports invalid characters |
| 2. Syntax analysis | `source/parser.py` | Recursive-descent parser, builds the AST, recovers from syntax errors |
| 3. Semantic analysis | `source/semantic.py` | Symbol table with scopes, declaration/scope/type checking |
| 4. Intermediate code | `source/tac.py` | Three-address code with labels and jumps |
| 5. Optimization | `source/optimizer.py` | 8 techniques, repeated until a fixed point |
| 6. Target code | `source/codegen.py` | Stack-machine instructions |
| Execution | `source/vm.py` | Virtual machine that runs the target code |
| Driver | `source/main.py` | Runs all phases and prints each stage |
| Tests | `source/run_tests.py` | Automated test runner |

## The MiniC language

- **Types:** `int`, `bool`
- **Statements:** declaration (optional initializer), assignment, `if / else`, `while`, `print(expr);`, `read(var);`, `{ }` blocks (each block is a new scope)
- **Operators (low to high precedence):** `||`, `&&`, `== !=`, `< > <= >=`, `+ -`, `* / %`, unary `- !`
- **Literals:** integers, `true`, `false`
- **Comments:** `// to end of line`

```c
// example
int i = 1;
int sum = 0;
while (i <= 5) {
    sum = sum + i;
    i = i + 1;
}
print(sum);
```

### Grammar (EBNF)

```
program      -> { declaration | statement } EOF
declaration  -> type IDENT [ "=" expr ] ";"
type         -> "int" | "bool"
statement    -> assignment ";"
              | "print" "(" expr ")" ";"
              | "read" "(" IDENT ")" ";"
              | "if" "(" expr ")" statement [ "else" statement ]
              | "while" "(" expr ")" statement
              | block
block        -> "{" { declaration | statement } "}"
assignment   -> IDENT "=" expr
expr         -> orExpr
orExpr       -> andExpr { "||" andExpr }
andExpr      -> equality { "&&" equality }
equality     -> relational { ("==" | "!=") relational }
relational   -> additive { ("<" | ">" | "<=" | ">=") additive }
additive     -> term { ("+" | "-") term }
term         -> unary { ("*" | "/" | "%") unary }
unary        -> ("-" | "!") unary | primary
primary      -> NUMBER | "true" | "false" | IDENT | "(" expr ")"
```

### Semantic rules

1. A variable must be declared before use; it cannot be declared twice in the same scope.
2. Inner blocks may shadow outer variables; a variable ends at its block's `}`.
3. `+ - * / %` and `< > <= >=` need `int` operands; comparisons produce `bool`.
4. `&& || !` need `bool` operands; `==` and `!=` need operands of the same type.
5. Assignments and initializers must match the variable's type.
6. `if` and `while` conditions must be `bool`; `read` works only on `int` variables.
7. Division or modulo by a literal zero is an error.

### Error classes

| Kind | Example | Message |
|---|---|---|
| Lexical | `int x = 5 @ 3;` | `invalid character '@'` |
| Syntax | `int x = ;` | `expected an expression, found ';'` |
| Semantic | `y = 5;` (undeclared) | `undeclared variable 'y'` |
| Runtime | `a / z` where `z` is 0 | `runtime error: division by zero` |

## Requirements

- Python 3.10 or newer (tested on 3.13). No external libraries are needed.

## How to run

Open a terminal in the `source` folder.

```
py main.py ../Testcases/valid4.mc                 # all phases + run the program
py main.py ../Testcases/valid5.mc --inputs 5      # give values for read() statements
py main.py ../Testcases/valid5.mc                 # ...or type them when asked
py main.py ../Testcases/valid1.mc --trace         # show the VM executing step by step
py main.py ../Testcases/valid1.mc --no-run        # show phases only
py main.py ../Testcases/valid1.mc --save          # also save the report in Outputs/
```

(On Linux/macOS use `python3` instead of `py`.)

Each phase can also be run on its own:

```
py lexer.py ../Testcases/valid1.mc        # token table
py parser.py ../Testcases/valid2.mc       # AST
py semantic.py ../Testcases/valid3.mc     # typed AST + symbol table
py tac.py ../Testcases/valid2.mc          # three-address code
py optimizer.py ../Testcases/valid4.mc    # before / after optimization
```

### Run all tests

```
py run_tests.py
```

This runs every test, prints a PASS/FAIL table, and writes `test_results.txt`, `test_results.csv` and `optimization_results.csv` to `Outputs/`.

## Test cases

| File | Purpose |
|---|---|
| `valid1.mc` | `while` loop, sum of 1..5 |
| `valid2.mc` | `if/else`, booleans, optimizer removes the whole branch |
| `valid3.mc` | Scopes and shadowing, `read`, even/odd |
| `valid4.mc` | The assignment's example: constant folding and propagation |
| `valid5.mc` | Factorial: loop, algebraic simplification, dead variable |
| `valid6.mc` | Operator precedence, associativity, negative division, booleans |
| `lex_error1.mc` | 3 lexical errors |
| `syntax_error1.mc` | 4 syntax errors (with recovery) |
| `semantic_error1.mc` | 9 semantic errors |
| `runtime_error1.mc` | Compiles, fails at run time |

## Optimizations implemented

Constant folding, constant propagation, copy propagation, algebraic simplification, redundant temporary elimination, constant branch folding, unreachable code removal, dead code elimination.
Propagation is per basic block (knowledge is discarded at labels). The test runner verifies that every optimized program gives the same output as its unoptimized version.

## Target machine

Stack machine with `PUSH LOAD STORE ADD SUB MUL DIV MOD NEG NOT LT GT LE GE EQ NE AND OR JMP JZ PRINT PRINTB READ HALT`. The full description is at the top of `source/codegen.py`.

## Design decisions and limitations

- `&&` and `||` evaluate both operands (no short-circuit evaluation).
- Integer division truncates toward zero, as in C.
- A variable declared without an initializer starts as `0` / `false`.
- Optimization is local to basic blocks; there is no global data-flow analysis.
- No functions, arrays, strings or floats.

## Folder structure

```
MiniC/
|-- source/        compiler source code
|-- Testcases/     test programs (.mc)
|-- Outputs/       saved outputs and test results
|-- screenshots/   screenshots of runs
|-- README.md
`-- report.pdf
```
