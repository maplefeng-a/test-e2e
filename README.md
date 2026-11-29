# test-e2e
E2E test repository for collaboration

## 使用与测试

`calculator.py` 提供四个四则运算函数：`add`、`subtract`、`multiply`、`divide`。

```python
from calculator import add, subtract, multiply, divide

add(1, 2)        # 3
subtract(5, 3)   # 2
multiply(4, 3)   # 12
divide(10, 2)    # 5.0
divide(1, 0)     # 抛出 ValueError
add("1", 2)      # 抛出 TypeError（非法输入）
```

运行测试（在仓库根目录）：

```bash
python -m unittest discover -v
```

测试位于 `tests/test_calculator.py`，覆盖四则运算、浮点运算、除零异常与非法输入。GitHub Actions 在 push 和 pull_request 时执行同一命令。
