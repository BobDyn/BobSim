"""Safe YAML reading with the optional compiled parser."""
from typing import Any, IO

import yaml

_SAFE_LOADER = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)


def safe_load(stream: str | bytes | IO) -> Any:
    """Parse standard YAML data, rejecting Python object constructors.

    Parameters
    ----------
    stream : str, bytes or file
        YAML content or an open text/binary stream.

    Returns
    -------
    Any
        The same standard YAML values as ``yaml.safe_load``. Installations
        without LibYAML use the Python safe loader automatically.
    """
    return yaml.load(stream, Loader=_SAFE_LOADER)
