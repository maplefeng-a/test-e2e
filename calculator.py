"""四则运算工具模块。

提供 add / subtract / multiply / divide 四个函数：

- 入参仅接受 int 或 float（bool 视为非法输入），否则抛 TypeError；
- divide 的除数为 0（含 0.0）时抛 ValueError。
"""


def _check_number(value, name):
    """校验操作数为 int 或 float，返回原值。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(
            f"{name} 必须是 int 或 float，实际为 {type(value).__name__}"
        )
    return value


def add(a, b):
    """返回 a + b。"""
    return _check_number(a, "a") + _check_number(b, "b")


def subtract(a, b):
    """返回 a - b。"""
    return _check_number(a, "a") - _check_number(b, "b")


def multiply(a, b):
    """返回 a * b。"""
    return _check_number(a, "a") * _check_number(b, "b")


def divide(a, b):
    """返回 a / b；除数为 0 时抛 ValueError。"""
    _check_number(a, "a")
    _check_number(b, "b")
    if b == 0:
        raise ValueError("除数不能为 0")
    return a / b