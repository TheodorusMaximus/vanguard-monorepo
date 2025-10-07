"""Submodule for the ConfigMixin."""
import logging
import platform
from typing import Iterable

from serial.tools.list_ports_common import ListPortInfo

from .. import common as nah_common

from .serial_device import SerialDevice


logger = logging.getLogger(__name__)


class ConfigMixin(SerialDevice):
    """Implement the select_devices of the SerialDevice class to prefer devices
    found in the NAH config.
    """
    def __init__(self, config_entry: str, **kwargs) -> None:
        super().__init__(**kwargs)

        self._config_entry_name = config_entry
        self._previous_preferred_device = None

        self.saved_fields = [
            'hwid',
            'device',
            'location',
            'serial_number',
            'vid',
            'pid',
        ]

    def select_devices(self, listed_ports: list[ListPortInfo]) -> Iterable[ListPortInfo]:
        """Overrides SerialDevice.select_devices to prefer the device that is in """
        preferred_device: dict = nah_common.config.get(self._config_entry_name, None)
        if preferred_device is not None and preferred_device != self._previous_preferred_device:
            logger.info('%s Config: Preferring device: %s', self.name,  preferred_device)
            self._previous_preferred_device = preferred_device
        else:
            preferred_device = {}

        ports = listed_ports.copy()
        ports.sort(key = lambda x: x.device)
        if platform.system() == 'Windows':
            ports.sort(
                key=lambda x: x.device == preferred_device.get('device', None),
                reverse=True)
        else:
            ports.sort(
                key=lambda x: x.hwid == preferred_device.get('hwid', None),
                reverse=True)

        yield from ports

    def device_selected(self, device_info: ListPortInfo) -> None:
        """Overrides SerialDevice.device_selected"""
        entry = {}
        for key in self.saved_fields:
            entry[key] = getattr(device_info, key, None)
        nah_common.config[self._config_entry_name] = entry
