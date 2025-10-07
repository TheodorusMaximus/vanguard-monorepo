"""The interface required to build a UI from.

Author: Nick Gunderson 2022
"""
import abc


class UIInterface(abc.ABC):
    """User Interface Interface."""
    @abc.abstractmethod
    def __init__(self, name:str, controller) -> None:
        self.name = name
        self.controller = controller

    @abc.abstractmethod
    def tick(self) -> None:
        """Perform an update on the GUI."""

    @abc.abstractmethod
    def quit(self) -> None:
        """Gracefully quit the GUI"""
