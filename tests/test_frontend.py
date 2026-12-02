import pytest

from pycc import CompileError, UndefinedBehavior, parse, run_source, tokenize
from pycc import nodes as N


def status(src):
    return run_source(src)[0]


def test_tokens_and_positions():
    toks = tokenize("int x = 0x1F; /* c\n */ x <<= 'a';")
    kinds = [(t.kind, t.text) for t in toks]
    assert kinds[:5] == [("kw", "int"), ("ident", "x"), ("punct", "="), ("num", "0x1F"),
                         ("punct", ";")]
    assert toks[3].value == 31
    shift = next(t for t in toks if t.text == "<<=")
    assert (shift.line, shift.col) == (2, 7)
    assert toks[-3].value == 97


@pytest.mark.parametrize("lit,value", [
    (r"'\n'", 10), (r"'\0'", 0), (r"'\x41'", 65), (r"'\101'", 65), (r"'\xff'", -1),
    ("017", 15), ("0", 0), ("10u", 10),
])
def test_literals(lit, value):
    assert tokenize(lit)[0].value == value


def test_precedence_tree():
    prog = parse("int main() { return 1 + 2 * 3 << 1 == 14 && !0; }")
    ret = prog.functions[0].body.body[0]
    assert isinstance(ret.value, N.Binary) and ret.value.op == "&&"
    assert status("int main() { return 1 + 2 * 3 << 1 == 14 && !0; }") == 1


@pytest.mark.parametrize("expr,expected", [
    ("7 / 2", 3), ("-7 / 2", -3), ("-7 % 2", -1), ("7 % -2", 1),
    ("-8 >> 1", -4), ("~5", -6), ("2 - 3 - 4", -5), ("1 ? 2 : 3 ? 4 : 5", 2),
    ("(1, 2, 3)", 3), ("0x7fffffff", 2147483647), ("sizeof(int) + sizeof(char)", 5),
])
def test_expressions(expr, expected):
    assert status(f"int main() {{ return ({expr}) == {expected}; }}") == 1


def test_loops_scopes_and_calls():
    src = """
    int fib(int n);
    int fib(int n) { if (n < 2) return n; return fib(n - 1) + fib(n - 2); }
    int main() {
        int total = 0, i;
        for (i = 0; i < 10; i++) {
            if (i == 3) continue;
            if (i == 8) break;
            total += i;
        }
        int x = 1;
        { int x = 100; total += x; }
        do { x *= 2; } while (x < 50);
        for (int j = 0; j < 3; ++j) total++;
        return total + x + fib(10);
    }
    """
    # total = 0+1+2+4+5+6+7 = 25, +100, +3 = 128; x = 64; fib(10) = 55
    assert run_source(src) == ((128 + 64 + 55) & 0xFF, "")


def test_putchar_output():
    src = "int main() { int c; for (c = 'a'; c <= 'e'; c++) putchar(c); putchar(10); }"
    assert run_source(src) == (0, "abcde\n")


@pytest.mark.parametrize("src", [
    "int main() { return 1 / 0; }",
    "int main() { int x; return x; }",
    "int main() { return 2147483647 + 1; }",
    "int main() { return 1 << 32; }",
    "int main() { int m = -2147483647 - 1; return m / -1; }",
    "int main() { while (1) {} }",
])
def test_undefined_behaviour_is_reported(src):
    with pytest.raises(UndefinedBehavior):
        run_source(src)


@pytest.mark.parametrize("src,msg", [
    ("int main() { return 1 }", "expected ';'"),
    ("int main() { 3 = 4; }", "lvalue required"),
    ("int main() { return y; }", "'y' undeclared"),
    ("int main() { int a; int a; }", "redeclaration"),
    ("int main() { return f(); }", "undefined reference"),
    ("int main() { return 'ab; }", "unterminated character"),
    ("int main() { return 09; }", "invalid number"),
])
def test_errors(src, msg):
    with pytest.raises(CompileError, match=msg):
        run_source(src)
