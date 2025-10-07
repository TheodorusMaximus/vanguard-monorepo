"""Items related to message parsing."""
from typing import TypeVar

from .device import DeviceError


T = TypeVar('T')
Message = T
Messages = list[T]


class NotEnoughData(DeviceError):
    """Not Enough Data.

    This isn't an error, but rather an indication from the message parser that
    more data is needed to fully parse the message.
    """


class ParserError(DeviceError):
    """Data failed to parse."""
