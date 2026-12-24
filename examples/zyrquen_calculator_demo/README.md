# ZYRQUEN Calculator Demo

A small Python calculator with unit tests and no third-party dependencies.

## Requirements
- Python 3.9 or newer

## Run tests
```bash
python -m unittest -v
```

## Usage
```python
from calculator import add, subtract, multiply, divide

print(add(2, 3))
print(divide(8, 2))
```

Division by zero raises ZeroDivisionError.
