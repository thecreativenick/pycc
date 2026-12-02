"""Reference interpreter for the AST.

It is the oracle for the code generator: a program compiled by pycc and run on x86-64 must
produce the same exit code and output as this interpreter (and as gcc). Ints are 32-bit
two's complement. Undefined behaviour that gcc would not catch at run time (division by
zero, INT_MIN / -1, bad shift counts, reading an uninitialised local) raises
UndefinedBehavior instead of silently picking a value, so the fuzzer can skip those programs.
"""

from __future__ import annotations

from . import nodes as N
from .lexer import CompileError

INT_MIN = -(2**31)


def wrap32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


class UndefinedBehavior(Exception):
    pass


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


_UNSET = object()


class Interpreter:
    def __init__(self, program: N.Program, max_steps: int = 1_000_000):
        self.funcs: dict[str, N.Function] = {}
        for f in program.functions:
            prev = self.funcs.get(f.name)
            if prev is not None and len(prev.params) != len(f.params):
                raise CompileError(f"conflicting types for '{f.name}'", f.line)
            if prev is not None and prev.body is not None and f.body is not None:
                raise CompileError(f"redefinition of '{f.name}'", f.line)
            if prev is None or f.body is not None:
                self.funcs[f.name] = f
        self.output: list[str] = []
        self.steps = 0
        self.max_steps = max_steps
        self.depth = 0

    def run(self, entry: str = "main") -> int:
        return self.call(entry, [], line=0)

    # calls and scopes

    def call(self, name: str, args: list[int], line: int) -> int:
        if name == "putchar" and name not in self.funcs:
            self.output.append(chr(args[0] & 0xFF))
            return args[0] & 0xFF
        f = self.funcs.get(name)
        if f is None or f.body is None:
            raise CompileError(f"undefined reference to '{name}'", line)
        if len(args) != len(f.params):
            raise CompileError(f"wrong number of arguments to '{name}'", line)
        self.depth += 1
        if self.depth > 2000:
            raise UndefinedBehavior("call depth limit (stack overflow)")
        scopes = [dict(zip(f.params, args))]
        try:
            self.exec_block(f.body.body, scopes)
        except _Return as r:
            return 0 if r.value is None else r.value
        finally:
            self.depth -= 1
        # Falling off the end of main returns 0; for other functions using the value is UB.
        return 0

    def lookup(self, scopes, name: str, line: int) -> dict:
        for scope in reversed(scopes):
            if name in scope:
                return scope
        raise CompileError(f"'{name}' undeclared", line)

    # statements

    def exec_block(self, body, scopes):
        scopes.append({})
        try:
            for stmt in body:
                self.exec(stmt, scopes)
        finally:
            scopes.pop()

    def exec(self, s: N.Node, scopes):
        self.steps += 1
        if self.steps > self.max_steps:
            raise UndefinedBehavior("step limit reached (infinite loop?)")
        match s:
            case N.Decl(name=name, init=init):
                if name in scopes[-1]:
                    raise CompileError(f"redeclaration of '{name}'", s.line)
                scopes[-1][name] = _UNSET if init is None else self.eval(init, scopes)
            case N.Block(body=body, scoped=True):
                self.exec_block(body, scopes)
            case N.Block(body=body, scoped=False):
                for stmt in body:
                    self.exec(stmt, scopes)
            case N.ExprStmt(expr=expr):
                if expr is not None:
                    self.eval(expr, scopes)
            case N.If(test=test, then=then, other=other):
                if self.eval(test, scopes):
                    self.exec_stmt_scoped(then, scopes)
                elif other is not None:
                    self.exec_stmt_scoped(other, scopes)
            case N.While(test=test, body=body):
                while self.eval(test, scopes):
                    if self.loop_body(body, scopes):
                        break
            case N.DoWhile(body=body, test=test):
                while True:
                    if self.loop_body(body, scopes):
                        break
                    if not self.eval(test, scopes):
                        break
            case N.For(init=init, test=test, step=step, body=body):
                scopes.append({})
                try:
                    if init is not None:
                        self.exec(init, scopes)
                    while test is None or self.eval(test, scopes):
                        if self.loop_body(body, scopes):
                            break
                        if step is not None:
                            self.eval(step, scopes)
                finally:
                    scopes.pop()
            case N.Return(value=value):
                raise _Return(None if value is None else self.eval(value, scopes))
            case N.Break():
                raise _Break()
            case N.Continue():
                raise _Continue()
            case _:
                raise CompileError(f"unknown statement {type(s).__name__}", s.line)

    def exec_stmt_scoped(self, s, scopes):
        # A single statement in if/loop bodies is its own scope in C.
        if isinstance(s, (N.Decl, N.Block)) and not (isinstance(s, N.Block) and s.scoped):
            self.exec_block([s], scopes)
        else:
            self.exec(s, scopes)

    def loop_body(self, body, scopes) -> bool:
        """Run one iteration; return True if the loop should stop (break)."""
        try:
            self.exec_stmt_scoped(body, scopes)
        except _Break:
            return True
        except _Continue:
            pass
        return False

    # expressions

    def read(self, name: str, scopes, line: int) -> int:
        v = self.lookup(scopes, name, line)[name]
        if v is _UNSET:
            raise UndefinedBehavior(f"line {line}: '{name}' is used uninitialized")
        return v

    def eval(self, e: N.Node, scopes) -> int:
        match e:
            case N.Num(value=v):
                return wrap32(v)
            case N.Var(name=name):
                return self.read(name, scopes, e.line)
            case N.Unary(op=op, operand=x):
                v = self.eval(x, scopes)
                if op == "-":
                    if v == INT_MIN:
                        raise UndefinedBehavior(f"line {e.line}: negation of INT_MIN")
                    return -v
                if op == "+":
                    return v
                if op == "!":
                    return int(v == 0)
                return wrap32(~v)
            case N.Binary(op="&&", left=a, right=b):
                return int(bool(self.eval(a, scopes)) and bool(self.eval(b, scopes)))
            case N.Binary(op="||", left=a, right=b):
                return int(bool(self.eval(a, scopes)) or bool(self.eval(b, scopes)))
            case N.Binary(op=",", left=a, right=b):
                self.eval(a, scopes)
                return self.eval(b, scopes)
            case N.Binary(op=op, left=a, right=b):
                return self.arith(op, self.eval(a, scopes), self.eval(b, scopes), e.line)
            case N.Cond(test=t, then=a, other=b):
                return self.eval(a, scopes) if self.eval(t, scopes) else self.eval(b, scopes)
            case N.Assign(op=op, target=N.Var(name=name), value=value):
                scope = self.lookup(scopes, name, e.line)
                if op == "=":
                    v = self.eval(value, scopes)
                else:
                    old = self.read(name, scopes, e.line)
                    v = self.arith(op[:-1], old, self.eval(value, scopes), e.line)
                scope[name] = v
                return v
            case N.IncDec(op=op, prefix=prefix, target=N.Var(name=name)):
                scope = self.lookup(scopes, name, e.line)
                old = self.read(name, scopes, e.line)
                new = self.arith("+" if op == "++" else "-", old, 1, e.line)
                scope[name] = new
                return new if prefix else old
            case N.Call(name=name, args=args):
                return self.call(name, [self.eval(a, scopes) for a in args], e.line)
        raise CompileError(f"unknown expression {type(e).__name__}", e.line)

    @staticmethod
    def arith(op: str, a: int, b: int, line: int) -> int:
        if op in ("+", "-", "*"):
            r = a + b if op == "+" else a - b if op == "-" else a * b
            if r != wrap32(r):
                raise UndefinedBehavior(f"line {line}: signed overflow in '{op}'")
            return r
        if op in ("/", "%"):
            if b == 0:
                raise UndefinedBehavior(f"line {line}: division by zero")
            if a == INT_MIN and b == -1:
                raise UndefinedBehavior(f"line {line}: INT_MIN {op} -1 overflows")
            q = abs(a) // abs(b)
            if (a < 0) != (b < 0):
                q = -q
            return q if op == "/" else a - q * b
        if op in ("<<", ">>"):
            if b < 0 or b >= 32:
                raise UndefinedBehavior(f"line {line}: shift count {b} out of range")
            if op == ">>":
                return a >> b
            if a < 0 or (a << b) != wrap32(a << b):
                raise UndefinedBehavior(f"line {line}: left shift overflows")
            return a << b
        if op == "&":
            return a & b
        if op == "|":
            return a | b
        if op == "^":
            return a ^ b
        if op == "==":
            return int(a == b)
        if op == "!=":
            return int(a != b)
        if op == "<":
            return int(a < b)
        if op == "<=":
            return int(a <= b)
        if op == ">":
            return int(a > b)
        if op == ">=":
            return int(a >= b)
        raise CompileError(f"unknown operator '{op}'", line)


def run_source(src: str) -> tuple[int, str]:
    """Parse and run a program. Returns (exit status as the OS sees it, stdout)."""
    from .parser import parse

    interp = Interpreter(parse(src))
    status = interp.run()
    return status & 0xFF, "".join(interp.output)
