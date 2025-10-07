"""List programs that are available under nah.tools.serial"""

# TODO: Make this list modules dynamically.
# TODO: Find connected devices - RMLD, Gimbal, Rangefinder, UPS, etc.


def main() -> None:
    """List programs that are available under nah.tools.serial"""
    print('Programs that are available under nah.tools.serial:')

    programs = [
        'combine_csv',
        'port_info',
        'recorder',
        'sclient',
        'sserver',
    ]
    for program in programs:
        print(f' - {program}')


if __name__ == '__main__':
    main()
