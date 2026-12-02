# pycc

A C compiler written in Python. It reads C source and writes x86-64 assembly that gcc's
assembler and linker turn into a real Linux program. Python stdlib only.

## Status

Early scaffold. Done so far:

- Lexer with line/column positions: decimal, octal and hex numbers, character literals with
  all escapes, comments, every C punctuator.
- Recursive-descent parser for a first C subset: `int`/`char`/`void` functions, prototypes,
  block-scoped locals, `if`/`else`, `while`, `do`/`while`, `for`, `break`, `continue`,
  `return`, and the full integer expression grammar with C precedence.
- A reference interpreter with 32-bit two's complement ints. It reports undefined behaviour
  (division by zero, signed overflow, bad shifts, uninitialised reads) instead of guessing,
  so a fuzzer can throw those programs away.

## Planned milestones

1. Code generator: AST to x86-64 assembly (System V ABI), stack-based first; programs
   assembled and linked with `gcc` and checked against the interpreter.
2. Types: pointers, arrays, `char`, `long`, structs, unions, typedef, casts and the usual
   arithmetic conversions.
3. A preprocessor (`#include`, `#define` with arguments, `#if`), string literals, globals,
   and calls into libc (`printf`, `malloc`).
4. A random program generator (Csmith-style, no UB) for differential testing against gcc.
5. Optimisation: IR in SSA form, register allocation by linear scan, constant folding.

## Success bar

pycc compiles a corpus of 200 hand-written test programs and 10,000 randomly generated ones,
and every one prints the same output and exits with the same code as with `gcc -O0`.

## Development

```bash
pip install -e .[dev]
pytest
```
