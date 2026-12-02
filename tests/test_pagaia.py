from pagaia import __version__


def test_imports():
    from pagaia import nss


def test_known_aliases():
    from pagaia import list_aliases
    A = list_aliases()
    assert 'barnard' in A
    assert 'proxima' in A


def test_something():
    pass