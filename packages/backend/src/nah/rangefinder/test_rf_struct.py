import pytest

from .rf_struct import build_message, parse_data, Commands, NotEnoughData, ParserError


GOOD_MESSAGE = (b'\xAE\xA7'  # Header
                b'\x04'      # Data Length (no extra data)
                b'\x79'      # Address
                b'\x05'      # Command
                b''          # Data ('')
                b'\x82'      # Checksum
                b'\xBC\xBE'  # End
)

DATA_MESSAGE = (b'\xAE\xA7'  # Header
                b'\x08'      # Data Length (no extra data)
                b'\x79'      # Address
                b'\x05'      # Command
                b'\x40\x40\x40\x40'  # Data
                b'\x86'      # Checksum
                b'\xBC\xBE'  # End
)


def test_good_message():
    message, offset = parse_data(GOOD_MESSAGE)
    assert offset == len(GOOD_MESSAGE), 'returned offset incorrect'
    assert message.data_len == 4
    assert message.address == 0x79
    assert message.command == 5
    assert message.data == b''
    assert message.checksum == 0x82


def test_data_message():
    message, offset = parse_data(DATA_MESSAGE)
    assert offset == len(DATA_MESSAGE)
    assert message.data == b'\x40\x40\x40\x40'
    assert message.checksum == 0x86


def test_NotEnoughDataError():
    with pytest.raises(NotEnoughData):
        parse_data(b'\xAE')

    with pytest.raises(NotEnoughData):
        parse_data(b'\x00')

    with pytest.raises(NotEnoughData):
        parse_data(b'\xAE\xA7\x01')


def test_bad_header():
    with pytest.raises(ParserError):
        parse_data(b'\xAE\xA5')

    with pytest.raises(ParserError):
        parse_data(b'HI')


def test_build_message():
    build_good_message = build_message(Commands.SINGLE_MEASUREMENT, address=0x79)
    assert build_good_message == GOOD_MESSAGE

    build_data_message = build_message(
        Commands.SINGLE_MEASUREMENT, data=b'\x40\x40\x40\x40', address=0x79)
    assert build_data_message == DATA_MESSAGE

    build_data_message = build_message(
        Commands.SINGLE_MEASUREMENT, data=[0x40] * 4, address=0x79)
    assert build_data_message == DATA_MESSAGE

def test_build_message_address():
    build_message(Commands.READ_VERSION)
    build_message(Commands.READ_VERSION, address=79)
    build_message(Commands.READ_VERSION, address=239)
    build_message(Commands.READ_VERSION, address=0xEF)

    with pytest.raises(ValueError):
        build_message(Commands.READ_VERSION, address=-1)
    with pytest.raises(ValueError):
        build_message(Commands.READ_VERSION, address=0xF0)
    with pytest.raises(ValueError):
        build_message(Commands.READ_VERSION, address=240)
    with pytest.raises(ValueError):
        build_message(Commands.READ_VERSION, address=1000)
