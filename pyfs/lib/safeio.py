# Writing a file so that a power cut or a full disk never leaves half of it:
# the new contents go to NAME.new first and replace NAME only when complete.
import os


def write(path, data):
    """Replace the file `path` with `data` (str or bytes). Raises OSError (the old
    contents stay) when it cannot be written."""
    new = path + ".new"
    try:
        with open(new, "w" if isinstance(data, str) else "wb") as f:
            f.write(data)
    except OSError:
        _remove(new)
        raise
    _remove(path)                   # FAT cannot rename over a file
    os.rename(new, path)


def recover(path):
    """After a cut between the two last steps only NAME.new exists: put it back."""
    try:
        os.stat(path)
    except OSError:
        try:
            os.rename(path + ".new", path)
        except OSError:
            pass


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass
