# The desktop clipboard, shared by every window: one piece of text, or a list of files.
_text = ""
_files = ([], False)


def get():
    return _text


def set(s):
    global _text, _files
    _text = str(s)
    _files = ([], False)


def set_files(paths, cut=False):
    """Copy (or cut) files: apps that paste text get their paths."""
    global _text, _files
    _files = (list(paths), bool(cut))
    _text = "\n".join(_files[0])


def get_files():
    """([paths], cut?) — an empty list when what was copied is not files."""
    return _files
