# pyright, ruff, mypy baseline (2026-12-12, feat/v1 c138db6)

Commands: `pixi run ruff check src tests` -> "All checks passed!"; `pixi run mypy` -> "Success:
no issues found in 42 source files";
`npx -y pyright@1.1 --pythonpath .pixi/envs/default/bin/python src tests`
(pyright is not a project tool; basic mode, no pyrightconfig):

```text
src/zotpair/engine.py
  src/zotpair/engine.py:694:17 - error: Argument of type "tuple[str, str]" cannot be assigned to parameter "key" of type "tuple[Side, str]" in function "__setitem__"
    "tuple[str, str]" is not assignable to "tuple[Side, str]"
      Tuple entry 1 is incorrect type
        Type "str" is not assignable to type "Side"
          "str" is not assignable to type "Literal['personal']"
          "str" is not assignable to type "Literal['group']" (reportArgumentType)
tests/conftest.py
  tests/conftest.py:110:16 - error: Type "Literal[1]" is not assignable to declared type "classproperty[float]"
    "Literal[1]" is not assignable to "classproperty[float]" (reportAssignmentType)
tests/test_auth.py
  tests/test_auth.py:186:13 - error: Method "log_message" overrides class "BaseHTTPRequestHandler" in an incompatible manner
    Parameter 2 mismatch: base parameter "format" is keyword parameter, override parameter is position-only (reportIncompatibleMethodOverride)
3 errors, 0 warnings, 0 informations
```
