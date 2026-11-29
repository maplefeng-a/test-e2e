"""Simple greeting helper."""


def greet(name):
    """Return a greeting for ``name``.

    An empty name yields a bare greeting, otherwise the greeting
    includes the given name.
    """
    if not name:
        return "Hello!"
    return "Hello, {name}!".format(name=name)