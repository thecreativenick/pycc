"""Recursive-descent parser for the C subset.

Supported so far: functions returning int or void with int parameters, prototypes,
block-scoped int/char locals, if/else, while, do/while, for, break, continue, return,
and the full C expression grammar on ints (assignment ops, ?:, logical, bitwise,
comparison, shifts, arithmetic, unary, prefix/postfix ++/--, calls).
"""

from __future__ import annotations

from .lexer import CompileError, Token, tokenize
from . import nodes as N

# Binary operator precedence (higher binds tighter). All are left-associative.
BINARY_PREC = {
    "||": 1, "&&": 2, "|": 3, "^": 4, "&": 5,
    "==": 6, "!=": 6,
    "<": 7, "<=": 7, ">": 7, ">=": 7,
    "<<": 8, ">>": 8,
    "+": 9, "-": 9,
    "*": 10, "/": 10, "%": 10,
}
ASSIGN_OPS = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}
TYPE_KEYWORDS = {"int", "char", "void"}


def parse(src: str) -> N.Program:
    return Parser(tokenize(src)).program()


class Parser:
    def __init__(self, tokens: list[Token]):
        self.toks = tokens
        self.pos = 0

    # helpers

    @property
    def tok(self) -> Token:
        return self.toks[self.pos]

    def at(self, text: str) -> bool:
        t = self.tok
        return t.kind in ("punct", "kw") and t.text == text

    def accept(self, text: str) -> bool:
        if self.at(text):
            self.pos += 1
            return True
        return False

    def expect(self, text: str) -> Token:
        if not self.at(text):
            self.error(f"expected '{text}' but found {self.describe(self.tok)}")
        t = self.tok
        self.pos += 1
        return t

    def ident(self) -> Token:
        if self.tok.kind != "ident":
            self.error(f"expected identifier but found {self.describe(self.tok)}")
        t = self.tok
        self.pos += 1
        return t

    def error(self, msg: str):
        raise CompileError(msg, self.tok.line, self.tok.col)

    @staticmethod
    def describe(t: Token) -> str:
        return "end of input" if t.kind == "eof" else f"'{t.text}'"

    # top level

    def program(self) -> N.Program:
        funcs: list[N.Function] = []
        while self.tok.kind != "eof":
            funcs.append(self.function())
        return N.Program(funcs, line=1)

    def type_spec(self) -> str:
        if self.tok.kind == "kw" and self.tok.text in TYPE_KEYWORDS:
            t = self.tok.text
            self.pos += 1
            return t
        self.error(f"expected a type but found {self.describe(self.tok)}")

    def function(self) -> N.Function:
        line = self.tok.line
        self.type_spec()
        name = self.ident().text
        self.expect("(")
        params: list[str] = []
        if self.at("void") and self.toks[self.pos + 1].text == ")":
            self.pos += 1
        elif not self.at(")"):
            while True:
                self.type_spec()
                params.append(self.ident().text)
                if not self.accept(","):
                    break
        self.expect(")")
        if self.accept(";"):
            return N.Function(name, params, None, line=line)
        return N.Function(name, params, self.block(), line=line)

    # statements

    def block(self) -> N.Block:
        line = self.expect("{").line
        body: list[N.Node] = []
        while not self.accept("}"):
            if self.tok.kind == "eof":
                self.error("expected '}' before end of input")
            body.append(self.statement())
        return N.Block(body, line=line)

    def declaration(self) -> N.Node:
        line = self.tok.line
        if self.type_spec() == "void":
            self.error("variable declared void")
        decls: list[N.Node] = []
        while True:
            name = self.ident()
            init = self.assignment() if self.accept("=") else None
            decls.append(N.Decl(name.text, init, line=name.line))
            if not self.accept(","):
                break
        self.expect(";")
        return decls[0] if len(decls) == 1 else N.Block(decls, scoped=False, line=line)

    def statement(self) -> N.Node:
        t = self.tok
        line = t.line
        if t.kind == "kw" and t.text in TYPE_KEYWORDS:
            return self.declaration()
        if self.at("{"):
            return self.block()
        if self.accept("return"):
            value = None if self.at(";") else self.expression()
            self.expect(";")
            return N.Return(value, line=line)
        if self.accept("if"):
            self.expect("(")
            test = self.expression()
            self.expect(")")
            then = self.statement()
            other = self.statement() if self.accept("else") else None
            return N.If(test, then, other, line=line)
        if self.accept("while"):
            self.expect("(")
            test = self.expression()
            self.expect(")")
            return N.While(test, self.statement(), line=line)
        if self.accept("do"):
            body = self.statement()
            self.expect("while")
            self.expect("(")
            test = self.expression()
            self.expect(")")
            self.expect(";")
            return N.DoWhile(body, test, line=line)
        if self.accept("for"):
            self.expect("(")
            if self.tok.kind == "kw" and self.tok.text in TYPE_KEYWORDS:
                init = self.declaration()  # eats the ';'
            else:
                init = None if self.at(";") else N.ExprStmt(self.expression(), line=line)
                self.expect(";")
            test = None if self.at(";") else self.expression()
            self.expect(";")
            step = None if self.at(")") else self.expression()
            self.expect(")")
            return N.For(init, test, step, self.statement(), line=line)
        if self.accept("break"):
            self.expect(";")
            return N.Break(line=line)
        if self.accept("continue"):
            self.expect(";")
            return N.Continue(line=line)
        if self.accept(";"):
            return N.ExprStmt(None, line=line)
        expr = self.expression()
        self.expect(";")
        return N.ExprStmt(expr, line=line)

    # expressions

    def expression(self) -> N.Node:
        expr = self.assignment()
        while self.at(","):
            line = self.tok.line
            self.pos += 1
            expr = N.Binary(",", expr, self.assignment(), line=line)
        return expr

    def assignment(self) -> N.Node:
        left = self.conditional()
        if self.tok.kind == "punct" and self.tok.text in ASSIGN_OPS:
            op = self.tok
            self.pos += 1
            if not isinstance(left, N.Var):
                raise CompileError("lvalue required as left operand of assignment",
                                   op.line, op.col)
            return N.Assign(op.text, left, self.assignment(), line=op.line)
        return left

    def conditional(self) -> N.Node:
        test = self.binary(1)
        if self.at("?"):
            line = self.tok.line
            self.pos += 1
            then = self.expression()
            self.expect(":")
            return N.Cond(test, then, self.conditional(), line=line)
        return test

    def binary(self, min_prec: int) -> N.Node:
        left = self.unary()
        while True:
            t = self.tok
            prec = BINARY_PREC.get(t.text) if t.kind == "punct" else None
            if prec is None or prec < min_prec:
                return left
            self.pos += 1
            right = self.binary(prec + 1)
            left = N.Binary(t.text, left, right, line=t.line)

    def unary(self) -> N.Node:
        t = self.tok
        if t.kind == "punct" and t.text in ("-", "+", "!", "~"):
            self.pos += 1
            return N.Unary(t.text, self.unary(), line=t.line)
        if t.kind == "punct" and t.text in ("++", "--"):
            self.pos += 1
            target = self.unary()
            if not isinstance(target, N.Var):
                raise CompileError(f"lvalue required as operand of '{t.text}'", t.line, t.col)
            return N.IncDec(t.text, True, target, line=t.line)
        if self.accept("sizeof"):
            # Only sizeof(int) / sizeof(char) / sizeof expr on ints for now.
            if self.at("(") and self.toks[self.pos + 1].text in ("int", "char"):
                self.pos += 1
                ty = self.type_spec()
                self.expect(")")
                return N.Num(4 if ty == "int" else 1, line=t.line)
            self.unary()
            return N.Num(4, line=t.line)
        return self.postfix()

    def postfix(self) -> N.Node:
        expr = self.primary()
        while self.tok.kind == "punct" and self.tok.text in ("++", "--"):
            t = self.tok
            if not isinstance(expr, N.Var):
                raise CompileError(f"lvalue required as operand of '{t.text}'", t.line, t.col)
            self.pos += 1
            expr = N.IncDec(t.text, False, expr, line=t.line)
        return expr

    def primary(self) -> N.Node:
        t = self.tok
        if t.kind == "num":
            self.pos += 1
            return N.Num(t.value, line=t.line)
        if t.kind == "ident":
            self.pos += 1
            if self.accept("("):
                args: list[N.Node] = []
                if not self.at(")"):
                    while True:
                        args.append(self.assignment())
                        if not self.accept(","):
                            break
                self.expect(")")
                return N.Call(t.text, args, line=t.line)
            return N.Var(t.text, line=t.line)
        if self.accept("("):
            expr = self.expression()
            self.expect(")")
            return expr
        self.error(f"expected expression before {self.describe(t)}")
