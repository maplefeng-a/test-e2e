"""calculator 模块的单元测试。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from calculator import add, divide, multiply, subtract  # noqa: E402


class TestArithmetic(unittest.TestCase):
    """四则运算的基本用例。"""

    def test_add(self):
        self.assertEqual(add(2, 3), 5)
        self.assertEqual(add(-2, 3), 1)
        self.assertEqual(add(0, 0), 0)

    def test_subtract(self):
        self.assertEqual(subtract(5, 3), 2)
        self.assertEqual(subtract(3, 5), -2)
        self.assertEqual(subtract(0, 0), 0)

    def test_multiply(self):
        self.assertEqual(multiply(4, 3), 12)
        self.assertEqual(multiply(-4, 3), -12)
        self.assertEqual(multiply(0, 100), 0)

    def test_divide(self):
        self.assertEqual(divide(10, 2), 5)
        self.assertEqual(divide(-10, 2), -5)


class TestFloat(unittest.TestCase):
    """浮点运算用例。"""

    def test_add_float(self):
        self.assertAlmostEqual(add(0.1, 0.2), 0.3, places=10)

    def test_multiply_float(self):
        self.assertAlmostEqual(multiply(1.5, 2.0), 3.0, places=10)

    def test_divide_float(self):
        self.assertAlmostEqual(divide(1.0, 3.0), 1 / 3, places=10)
        self.assertEqual(divide(7.5, 2.5), 3.0)


class TestDivideByZero(unittest.TestCase):
    """除零必须抛 ValueError。"""

    def test_divide_by_zero_int(self):
        with self.assertRaises(ValueError):
            divide(1, 0)

    def test_divide_by_zero_float(self):
        with self.assertRaises(ValueError):
            divide(1.0, 0.0)


class TestInvalidInput(unittest.TestCase):
    """非法入参必须抛 TypeError。"""

    def test_string_operand(self):
        for func in (add, subtract, multiply, divide):
            with self.subTest(func=func.__name__):
                with self.assertRaises(TypeError):
                    func("1", 2)

    def test_none_operand(self):
        with self.assertRaises(TypeError):
            add(None, 1)

    def test_list_operand(self):
        with self.assertRaises(TypeError):
            multiply([1, 2], 3)

    def test_bool_operand(self):
        with self.assertRaises(TypeError):
            add(True, 1)


if __name__ == "__main__":
    unittest.main()