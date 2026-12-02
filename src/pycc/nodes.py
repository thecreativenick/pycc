"""AST node types. Every node keeps the line it came from for error messages."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Node:
    line: int = field(default=0, kw_only=True)


# Expressions

@dataclass
class Num(Node):
    value: int


@dataclass
class Var(Node):
    name: str


@dataclass
class Unary(Node):
    op: str  # "-", "+", "!", "~"
    operand: Node


@dataclass
class Binary(Node):
    op: str
    left: Node
    right: Node


@dataclass
class Assign(Node):
    op: str  # "=", "+=", ...
    target: Node
    value: Node


@dataclass
class IncDec(Node):
    op: str  # "++" or "--"
    prefix: bool
    target: Node


@dataclass
class Cond(Node):
    test: Node
    then: Node
    other: Node


@dataclass
class Call(Node):
    name: str
    args: list[Node]


# Statements

@dataclass
class Decl(Node):
    name: str
    init: Node | None


@dataclass
class ExprStmt(Node):
    expr: Node | None


@dataclass
class Block(Node):
    body: list[Node]
    scoped: bool = True  # False for "int a, b;" which declares into the enclosing scope


@dataclass
class If(Node):
    test: Node
    then: Node
    other: Node | None


@dataclass
class While(Node):
    test: Node
    body: Node


@dataclass
class DoWhile(Node):
    body: Node
    test: Node


@dataclass
class For(Node):
    init: Node | None
    test: Node | None
    step: Node | None
    body: Node


@dataclass
class Return(Node):
    value: Node | None


@dataclass
class Break(Node):
    pass


@dataclass
class Continue(Node):
    pass


# Top level

@dataclass
class Function(Node):
    name: str
    params: list[str]
    body: Block | None  # None for a prototype


@dataclass
class Program(Node):
    functions: list[Function]
