# test_e2e.py is a standalone script (run via `python tests/test_e2e.py`),
# not a pytest-collectable suite — keep pytest from collecting it.
collect_ignore = ["test_e2e.py"]
