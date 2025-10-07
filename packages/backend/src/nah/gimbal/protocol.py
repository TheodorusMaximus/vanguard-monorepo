"""Implement message protocols as defined in SimpleBGC32 Serial API protocol specification."""
import struct
from threading import Lock

import crc


MAX_DATA_SIZE = 250  # Gimbal has a receive buffer of 255 bytes. Leave room for header and checks.


class ParseError(Exception):
    """Error parsing data."""


class InvalidStartByte(ParseError):
    """The first byte is not a valid start byte."""


class NotEnoughDataError(ParseError):
    """Not enough data to parse message."""


class ChecksumError(ParseError):
    """Header or payload checksum mismatch."""


crc16calc = crc.Calculator(
    crc.Configuration(
        width=16,
        polynomial=0x8005,
        init_value=0x0000,
        final_xor_value=0x0000,
        reverse_input=True,
        reverse_output=False,
    ),
    optimized=True,
)
# TODO: The current crc module is not thread-safe. Create calculators for
#       different threads or use a different module? Would like to not use a
#       Lock.
crc_lock = Lock()


class Version1:
    """Build and parse messages according to Serial API message protocol 1."""
    START_BYTE = 0x3E  # '>'

    @staticmethod
    def build(command: int, data: bytes =b'') -> bytes:
        """Build Request Message from the command and payload data."""
        if len(data) > MAX_DATA_SIZE:
            raise ValueError(f'Too much data provided. Max 250 bytes (provided {len(data)})')
        parts = [
            Version1.START_BYTE,
            command,
            len(data),
            (command + len(data)) & 0xFF,
        ]
        message = bytes(parts) + data + bytes((sum(data) & 0xFF,))
        return message

    @staticmethod
    def parse(data: bytes) -> tuple[int, bytes, int]:
        """Attempt to parse a message. Raises a ParseError derivative if problems."""
        try:
            if data[0] != Version1.START_BYTE:
                raise InvalidStartByte(
                    f'Invalid start character ({chr(data[0])!r} != {chr(Version1.START_BYTE)!r})')
            command = data[1]
            payload_length = data[2]
            header_checksum = data[3]
            payload_checksum = data[4 + payload_length]
        except IndexError as exc:
            raise NotEnoughDataError from exc
        actual_header_checksum = (command + payload_length) & 0xFF
        if actual_header_checksum != header_checksum:
            raise ChecksumError(f'Header Checksum Failed (exp: {header_checksum}, '
                            f'actual: {actual_header_checksum})')
        payload = data[4:4+payload_length]
        actual_payload_checksum = sum(payload) & 0xFF
        if actual_payload_checksum != payload_checksum:
            raise ChecksumError(f'Payload Checksum Failed (exp: {payload_checksum}, '
                            f'actual: {actual_payload_checksum})')
        return (command, payload, 5+payload_length)


class Version2:
    """Build and parse messages according to Serial API message protocol 2."""
    START_BYTE = 0x24  # '$'

    @staticmethod
    def build(command: int, data: bytes =b'') -> bytes:
        """Build Request Message from the command and payload data."""
        if len(data) > MAX_DATA_SIZE:
            raise ValueError(f'Too much data provided. Max 250 bytes (provided {len(data)})')
        parts = [
            Version2.START_BYTE,
            command,
            len(data),
            (command + len(data)) & 0xFF,
        ]
        pre_message = bytes(parts) + data
        with crc_lock:
            crc_value = crc16calc.checksum(pre_message[1:])
        message = pre_message + struct.pack('<H', crc_value)
        return message

    @staticmethod
    def parse(data: bytes) -> tuple[int, bytes, int]:
        """Attempt to parse a message. Raises a ValueError if problems."""
        try:
            if data[0] != Version2.START_BYTE:
                raise InvalidStartByte(
                    f'Invalid start character ({chr(data[0])!r} != {chr(Version2.START_BYTE)!r})')
            command = data[1]
            payload_length = data[2]
            header_checksum = data[3]
            payload = data[4:4+payload_length]
            message_crc = struct.unpack_from('<H', data, 4 + payload_length)[0]
        except (IndexError, struct.error) as exc:
            raise NotEnoughDataError from exc
        with crc_lock:
            calculated_crc = crc16calc.checksum(data[1:4+payload_length])
        if message_crc != calculated_crc:
            raise ChecksumError(f'Message CRC Failed (recv: {message_crc}, calc: {calculated_crc})')
        calc_header_checksum = (command + payload_length) & 0xFF
        if calc_header_checksum != header_checksum:
            raise ChecksumError(f'Header Checksum Failed (exp: {header_checksum}, '
                            f'actual: {calc_header_checksum})')
        return (command, payload, 6+payload_length)
