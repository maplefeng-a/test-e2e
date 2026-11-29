"""Unit tests for hello.greet."""

import unittest

from hello import greet


class GreetTest(unittest.TestCase):
    def test_greet_with_name(self):
        self.assertEqual(greet("Alice"), "Hello, Alice!")

    def test_greet_with_empty_name(self):
        self.assertEqual(greet(""), "Hello!")


if __name__ == "__main__":
    unittest.main()