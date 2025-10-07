'''
Running this creates a server at localhost:8081 with endpoints "camera",
"sensors", and "settings".

The camera endpoint represents the current state of the code which passes GIF
images. It will likely change.

Author: Nick Gunderson (2022)
'''
from base64 import b64decode
from dataclasses import dataclass
from functools import wraps
import math
from pathlib import Path
from random import random
from threading import Thread, Condition
from time import sleep, time
from wsgiref.simple_server import make_server

from pyramid.config import Configurator
from pyramid.request import Request
from pyramid.response import Response, FileResponse
from pyramid.view import view_config


# Turns out the images had a lot in common. Couldn't help but split them up!
IMAGE_GIFS_BASE64_C1 = 'R0lGODlhyACWAHAAACH5BAEAAPwALAAAAADIAJYAhwAAAAAAMwAAZgAAmQAAzAAA/wArAAArMwArZgArmQArzAAr/wBVAABVMwBVZgBVmQBVzABV/wCAAACAMwCAZgCAmQCAzACA/wCqAACqMwCqZgCqmQCqzACq/wDVAADVMwDVZgDVmQDVzADV/wD/AAD/MwD/ZgD/mQD/zAD//zMAADMAMzMAZjMAmTMAzDMA/zMrADMrMzMrZjMrmTMrzDMr/zNVADNVMzNVZjNVmTNVzDNV/zOAADOAMzOAZjOAmTOAzDOA/zOqADOqMzOqZjOqmTOqzDOq/zPVADPVMzPVZjPVmTPVzDPV/zP/ADP/MzP/ZjP/mTP/zDP//2YAAGYAM2YAZmYAmWYAzGYA/2YrAGYrM2YrZmYrmWYrzGYr/2ZVAGZVM2ZVZmZVmWZVzGZV/2aAAGaAM2aAZmaAmWaAzGaA/2aqAGaqM2aqZmaqmWaqzGaq/2bVAGbVM2bVZmbVmWbVzGbV/2b/AGb/M2b/Zmb/mWb/zGb//5kAAJkAM5kAZpkAmZkAzJkA/5krAJkrM5krZpkrmZkrzJkr/5lVAJlVM5lVZplVmZlVzJlV/5mAAJmAM5mAZpmAmZmAzJmA/5mqAJmqM5mqZpmqmZmqzJmq/5nVAJnVM5nVZpnVmZnVzJnV/5n/AJn/M5n/Zpn/mZn/zJn//8wAAMwAM8wAZswAmcwAzMwA/8wrAMwrM8wrZswrmcwrzMwr/8xVAMxVM8xVZsxVmcxVzMxV/8yAAMyAM8yAZsyAmcyAzMyA/8yqAMyqM8yqZsyqmcyqzMyq/8zVAMzVM8zVZszVmczVzMzV/8z/AMz/M8z/Zsz/mcz/zMz///8AAP8AM/8AZv8Amf8AzP8A//8rAP8rM/8rZv8rmf8rzP8r//9VAP9VM/9VZv9Vmf9VzP9V//+AAP+AM/+AZv+Amf+AzP+A//+qAP+qM/+qZv+qmf+qzP+q///VAP/VM//VZv/Vmf/VzP/V////AP//M///Zv//mf//zP///wAAAAAAAAAAAAAAAA'  # pylint: disable=line-too-long
IMAGE_GIFS_BASE64_C4 = 'APcJHEiwoMGDCBMqXMiwocOHECNKnEixosWLGDNq3Mixo8ePIEOKHEmypMmTKFOqXMmypcuXMGPKnEmzps2bOHPq3Mmzp8+fQIMKHUq0qNGjSJMqXcq0qdOnUKNKn'  # pylint: disable=line-too-long
IMAGE_GIFS_BASE64_C2 = IMAGE_GIFS_BASE64_C1 + 'j/' + IMAGE_GIFS_BASE64_C4
IMAGE_GIFS_BASE64_C3 = IMAGE_GIFS_BASE64_C1 + 'iu' + IMAGE_GIFS_BASE64_C4 + 'Uq1qtWrWLNq3cq1q9evYMOKHUu2rNmzaNOqXcu2rdu3cOPKnUu3rt27ePPq3cu3r9+/gAMLHky4sOHDiBMrXsy4sePHkCNLnky5suXLmDNr/97MubPnz6B'  # pylint: disable=line-too-long
IMAGE_GIFS_BASE64 = [
    IMAGE_GIFS_BASE64_C2 + 'cpwGrZpVLNulPYqmyusWsNWzJYKW6psYtNKfCUtWzZUauM2tPpqmqtsYOXqNdiVK15XewMT9GsXr2DBZLNxpSvt8N62d8uefeVYr1my2LL1rXxYcV3KnPfWvds4tN62iU3rfWUWG1vVcqd5nQYadlrXskvbFlvWK9ndaT9bBS62LSrNxMN2Zas4uda2n51nPctVt/Sol5Ffl9r7uPXtTmlfpa0N3ulXzd/LL7VLN696ppr/vndavev8pnU9p79vFLd2/knV5dp+AA61GGYFJkXXVQkiNRptDR7FGm3NRVhUYVxZWNRdtLmnIVCFDcjWiPWV+NqHMnkmnmx4MYcXei+SKKOJJaLoEXUtttaVZNm5UlaH2WRHG2pnqciajRyNJ+KQQU521XmYzYZZbwJKFuRvSG40omwDJvYkhccd95lr473lW2JfnX6YZUtW/bjieezhxuCaOR3HpH104uSWeOjleROPW/p5k4tl1SWoTdBxdRVah86UpplYNirppJRWaumlmGaq6aacdurpp6CGKuqopJZq6qmopqrqqqy26uqrsMYq66y01mrrrbjmquuuvPbq66/ABivssMQWa+yxyCar7LLMNusn7LPQRivttNRWa+212Gar7bbcduvtt+CGK+645JZr7rnopqvupAEBADs=',  # pylint: disable=line-too-long
    IMAGE_GIFS_BASE64_C3 + 'zvgpdUlq2V9JeYZuWjTRHV9NeZUOVLVsq1xxZw8ZmGxvujalNp5rd+nfG4bJp2zaOEVsq3qmzSWOOcfg02KiLU69omnb20dsrDneVbRq2V9PCU4RN/vpy9RNZ077OGv7E58PPX7cvMbrz8r7x9xBx9M0mIETe/afagQ/FJlw2qzH4EGzE0SZhg9mQp92FDWEXHIcPZRcbiA7Fdt50JDKU3XApNkRcai0upBx6MSr0Ing1HoTeaSjmeJBzvN3mo0HKPTekQb29d+RAytHW45L7uEcjlAL9tx+VUZ644ZL6JYdllLvhCOV36WFp4pVUUjjflxn29uWOzmvVGKBBwclWo5IFnSZfjE4eZBqFMZbnJUEZ7kmihuzVN9B4p7U43HyDClRenymappp7Vxa5JYjS7bhmeeShkuOl5D2Hmmy65YicebbVRhtsQ0ZH23+plekjcb2h6gqUBb6q6JG6lecqlbThdy3elwraSqV0m37p7LPQRivttNRWa+212Gar7bbcduvtt+CGK+645JZr7rkvBQQAOw==',  # pylint: disable=line-too-long
    IMAGE_GIFS_BASE64_C3 + 'Dix5NurTp06hTq17NurXr17Bjy55Nu7bt27hz694dFluqbK94I0yFbRq24MILHgc+LTnB39KIOyeYTdqrbM2nC0SVLRt37QKrX0cFnvsradkocie/2nv3VBOtT/O+etr5V9gimkd/3Tpq7stl51A2xNlXnCvzsVcageJBBOBvvnWHIH2lFXieQ9NMSNwr9skXIYWiLecfQ9xlMyGI7rmXoWgEGschiQRGiGBB2RznYoKgPZieQiWm+J1Bv004oYKcRXhhQtxlON+MCiWInSvYeeYiegiVuKGSDUFJXIzSaWbefPAZVNx5wKG344BKmkigZu5BeVCQS2jaN9F1Q1aXWZIgbifejflRxKGKyF1W5nUEGchhhBlBaaKAlZF5pEBQekioRr8RWZmkAsnHHKIcUYnZk1EaqKSbuZXInYY1ypnbb+6xquNuvmED6pfC8Sdqf8JxtyF/nvK2JHaLTlfnbyzaZRgjeAIZiOyyzDbr7LPQRivttNRWa+212Gar7bbcduvtt+CGK+645MYVEAA7',  # pylint: disable=line-too-long
    IMAGE_GIFS_BASE64_C2 + 'Uq1qtWrWLNq3cq1q9evYMOKZZltrFlpZc2GxZYqrdqubbFNe+s1G9tXbulmRZUtm7RXerVmm+Zq2itpgff2PZw4q9/DeRtP5fvKcGTJUStjY4y56t9p2Vx1rop389zRUtGiAi0adWbWp11D/Tu4tWyn2TRXvv2UL9vLvJOGNow4ONPPdgEbX1p5+PLjh/E+V8o3t9/pwvn+xZ607WfuR9Hift0Ovmg2vnzLG21bWz1RbOeduxcat+38oXa934+JPn7///G15Qpw+1XE1oGpIKhgggz6lY13zfFF3IOPoZVKgRpJCBmEoGmI1oOb5SZXaXgRttiIfaGCoUawlcbegCBaJyFb4lmIVmHnwfbbihnhiGB+hE1jGm0DskeZeC3+BtoZjxpFN9hwr8iVm4mQxcbkSvHhWNiVOjWH43lc4vRbYQNaGeZMQrLXlopn1qRZgn1d2GZNRR543ZxomhadmXi6ZJl4YPYZE23aSSdoTPAZGeihLiW44Z2MtjQYZEVG6hKMEGJj6aUmGjYNm5uqVNtjkIaKUmElVmpqSo+NyNaqonYKH6iwllQZqh3WelJ1fJWpq0nxEafcr7bCxxmxI6Up5LDIhqQbn816RF601FZr7bXYZqvtttx26+234IYr7rjklmvuueimq+667Lbr7rvwxivvvPTWa++9+Cbmq+++/Pbr778AByzwwAQXbPDBCCes8MIMN+zwwxBHLPHEFCscEAA7',  # pylint: disable=line-too-long
]
IMAGE_GIF_BINS = [b64decode(image) for image in IMAGE_GIFS_BASE64]


@dataclass
class MockController:
    """A mock controller holding the data for the views."""
    selftest: dict
    sensors: dict
    settings: dict
    gif_counter: int = -1
    velocity: tuple[float, float, float] = (0, 0, 0)
    quitting: bool = False


mock_controller = MockController(
    selftest = {
        'start_time': None,
    },
    sensors = {
        'gps_coord': [
            -90.012345,   # lon
            45.012345,    # lat
            15.0,         # alt MSL (meters above Mean Sea Level)
        ],
        'gps_status': 0,  # enum, 0-No Error,
                          #       1-No Fix,
                          #       2-Other Error

        'gps_ts': time()-1,   # gps timestamp (s)
        'gps_extrap_coord': [  # gps extrapolated coord
                               # NOTE: This depends on the last two GPS readings
            -90.0,  # lon
            45.0,   # lat
            15.0,   # alt MSL (meters above Mean Sea Level)
        ],
        'speed': 30.3,    # speed (MPH)

        'gas_ppm': 34.5,  # gas measurement (PPM)
        'gas_status': 0,  # enum, 0-No Error,
                          #       1-Other Error

        'gas_ts': round(time() - 2, 1),  # gas timestamp (s)
        'gas_extrap_coord': [  # gas extrapolated coord
                               # NOTE: This depends on the last two GPS readings
            -90.0,  # lon
            45.0,   # lat
            15.0,   # alt MSL (meters above Mean Sea Level)
        ],
    },
    settings = {
        'gas_poi_threshold': 100.0,   # Gas Point-of-Interest Threshold
        'pipeline_file_data': '...',  # Pipeline KML file encoded as base 64.
    },
)


def add_controller(controller: MockController):
    '''Makes a controller object visible to the Pyramid views.'''
    def decorator(func):
        @wraps(func)
        def inner_view(request):
            return func(controller, request)
        return inner_view
    return decorator


def camera_generator(controller):
    """Generates a frame-by-frame image similar to what M-JPEG would do."""
    while not controller.quitting:
        controller.gif_counter += 1
        if controller.gif_counter >= len(IMAGE_GIF_BINS):
            controller.gif_counter = 0
        yield (
            b'--frame\r\n'
            b'Content-Type: image/gif\r\n\r\n'
            + IMAGE_GIF_BINS[controller.gif_counter] + b'\r\n\r\n'
        )
        sleep(0.25)


@view_config(
    route_name='camera',
)
@add_controller(mock_controller)
def send_camera_data(controller: MockController, request) -> Response:  # pylint: disable=unused-argument
    '''Send out camera image data at the sensors endpoint.'''
    response = Response(
        app_iter=camera_generator(controller),
        content_type='multipart/x-mixed-replace; boundary=frame',
    )
    return response


@view_config(
    route_name='sensors',
    renderer='json',
)
@add_controller(mock_controller)
def send_sensor_data(controller: MockController, request: Request) -> dict:  # pylint: disable=unused-argument
    '''Send out sensors json data at the sensors endpoint.'''
    current_time = time()
    #print('Time:', current_time)
    # Normally, the GPS gets a new value every second.
    while current_time > (controller.sensors['gps_ts'] + 1):
        old_time = controller.sensors['gps_ts']
        new_time = old_time + 1 + random()/100
        controller.sensors['gps_ts'] = new_time

        old_coord = controller.sensors['gps_coord']
        new_alt = old_coord[2] + 2 * (random()-0.5)
        if new_alt > 600:
            new_alt = 600
        elif new_alt < 300:
            new_alt = 300
        new_coord = controller.sensors['gps_coord'] = (
            old_coord[0] - 0.0005 - 0.0005*random()/1000,
            old_coord[1] + 0.0015 + 0.0015*random()/1000,
            new_alt,
        )

        controller.velocity = (
            (new_coord[0] - old_coord[0]) / (new_time - old_time),
            (new_coord[1] - old_coord[1]) / (new_time - old_time),
            (new_coord[2] - old_coord[2]) / (new_time - old_time),
        )
        meters = EarthDistanceSmall(old_coord, new_coord)
        controller.sensors['speed'] = meters / (new_time-old_time) * MPS_TO_MPH

    old_status = controller.sensors['gps_status']
    new_status = old_status + 1
    if new_status > 4:
        new_status = 0
    controller.sensors['gps_status'] = new_status

    controller.sensors['gas_ts'] = round(current_time - random()/2, 2)
    gas_random = random()
    if gas_random > (1 - 1/30):
        gas_value = gas_random * 1000  # 967-1000
    elif gas_random > 1/2:
        gas_value = gas_random * 100   # 50 - 100
    else:
        gas_value = gas_random * 20    # 0 - 10
    controller.sensors['gas_ppm'] = gas_value

    old_status = controller.sensors['gas_status']
    new_status = old_status + 1
    if new_status > 2:
        new_status = 0
    controller.sensors['gas_status'] = new_status

    coord = controller.sensors['gps_coord']
    velocity = controller.velocity

    gps_elapsed_time = current_time - controller.sensors['gps_ts']
    extrap_gps = extrapolate_coord(coord, velocity, gps_elapsed_time)
    controller.sensors['gps_extrap_coord'] = extrap_gps

    gas_elapsed_time = current_time - controller.sensors['gas_ts']
    extrap_gas = extrapolate_coord(coord, velocity, gas_elapsed_time)
    controller.sensors['gas_extrap_coord'] = extrap_gas

    return controller.sensors


@view_config(
    route_name='settings',
    renderer='json',
)
@add_controller(mock_controller)
def recv_settings_data(controller: MockController, request: Request) -> dict:
    '''Receive new (or updated?) settings at the settings endpoint.'''
    #print('In recv_settings_data...')
    #print(request)

    # POST - new data
    # PUT - update the complete set
    # PATCH - update selected fields
    if request.method == 'PATCH':
        try:
            new_settings = request.json_body
            print('New settings received:')
            print(new_settings)
            for (key, value) in new_settings.items():
                if key in controller.settings:
                    # TODO: value check
                    controller.settings[key] = value
                else:
                    ...  # TODO: These keys are silently ignored.
        except Exception as e:
            print(f'Failed with exception: {e!r}')
            raise
    #print('Leaving recv_settings_data...')
    return controller.settings


@view_config(route_name='init_selftest')
@add_controller(mock_controller)
def init_selftest(controller: MockController, request: Request) -> Response:
    """Initialize the RMLD Self-Test."""
    controller.selftest['start_time'] = time()
    return Response(b'RMLD Self-Test Initialized.', status=202)  # 202: request Accepted


@view_config(route_name='index')
def index_view(request):
    """Return the static index.html file."""
    return FileResponse(Path('src/nah/static/index.html'), request)


@view_config(route_name='shutdown')
def shutdown_view(request: Request) -> Response:
    """Return the static index.html file."""
    with cv:  # pylint: disable=used-before-assignment
        cv.notify_all()  # the global Condition defined in the 'if __main__'.
    return Response(b'Notified server of shutdown request.', status=202)  # 202: request Accepted


def extrapolate_coord(coord, velocity, elapsed_time):
    return (
        coord[0] + velocity[0] * elapsed_time,
        coord[1] + velocity[1] * elapsed_time,
        coord[2] + velocity[2] * elapsed_time,
    )


# NOTE: MPS_TO_MPH and EarthDistanceSmall were taken from the gpsd gps module
#       and adapted for this simple server.
MPS_TO_MPH = (1 / 0.44704)             # Meters/second to miles per hour, exact

def EarthDistanceSmall(c1, c2):
    """Distance in meters between two close points specified in degrees."""
    # This calculation is known as an Equirectangular Projection
    # fewer numeric issues for small angles that other methods
    # the main use here is for when Vincenty's fails to converge.
    (lat1, lon1, _) = c1  # NOTE: Added _
    (lat2, lon2, _) = c2  # NOTE: Added _
    avglat = (lat1 + lat2) / 2
    phi = math.radians(avglat)    # radians of avg latitude
    # meters per degree at this latitude, corrected for WGS84 ellipsoid
    # Note the wikipedia numbers are NOT ellipsoid corrected:
    # https://en.wikipedia.org/wiki/Decimal_degrees#Precision
    m_per_d = (111132.954 - 559.822 * math.cos(2 * phi) +
               1.175 * math.cos(4 * phi))
    dlat = (lat1 - lat2) * m_per_d
    dlon = (lon1 - lon2) * m_per_d * math.cos(phi)

    dist = math.sqrt(math.pow(dlat, 2) + math.pow(dlon, 2))
    return dist


class SampleEndpointsServer(Thread):
    """A simple server for serving up sample JSON code until it is implemented on the RPi."""
    def __init__(self):
        with Configurator() as config:
            config.add_static_view('static', path='nah:static')
            config.add_route('camera', '/camera')
            config.add_route('init_selftest', '/init_selftest')
            config.add_route('sensors', '/sensors')
            config.add_route('settings', '/settings')
            config.add_route('shutdown', '/shutdown')
            config.add_route('index', '/')
            config.scan()
            app = config.make_wsgi_app()
        self.server = make_server('0.0.0.0', 8081, app)

        super().__init__(name='Endpoint Server')

    def run(self):
        self.server.serve_forever()

    def stop(self):
        """Signal shutdown to the server and wait until it is finished."""
        self.server.shutdown()


if __name__ == '__main__':
    server = SampleEndpointsServer()
    server.start()
    print('Server running on localhost:8081')

    print('Press Ctrl-c to stop the server!')
    try:
        # Using a conditional variable to avoid spinning in the main thread
        # while waiting for Ctrl-C.
        cv = Condition()
        with cv:
            while True:
                cv.wait(timeout=1)
    except KeyboardInterrupt:
        pass
    finally:
        print('Shutting down the server.'
              ' (This can take up to two minutes;'
              ' Sending it a request will cause it to quit immediately.)')
        mock_controller.quitting = True
        server.stop()
