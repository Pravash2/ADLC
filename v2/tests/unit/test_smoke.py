import adlc


def test_package_imports_from_src() -> None:
    assert adlc.__file__ is not None
    assert adlc.__file__.endswith("src/adlc/__init__.py")
