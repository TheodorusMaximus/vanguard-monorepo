"""
Running this creates a server at localhost:8081 with various endpoints,
including "sensors", "report.zip", "settings", and others.

Note that the pyramid Configurator in the EndpointsServer class has the
controller passed into its "settings" argument, which is then added to the
pyramid registry. Generally, objects in the registry, which are accessible from
the requests, should be read only. In the case of our "settings" endpoint, other
code is needed to make it thread-safe. It may not be a big deal in our case
since we only expect to have one user at a time.

Author: Nick Gunderson (2022)
"""

import importlib.resources
from pathlib import Path
from threading import Thread
import time
from typing import Union
from wsgiref.simple_server import make_server

from pyramid.config import Configurator
from pyramid.request import Request
from pyramid.response import FileResponse, Response
from pyramid.view import view_config

from .__about__ import version
from . import common as nah_common
from .controller import ControllerThread
from . import rmld
from .userinterface import UIInterface


class EndpointsServer(UIInterface, Thread):
    """A simple server for serving up JSON code at the appropriate endpoints."""

    def __init__(self, name: str, controller: ControllerThread):
        with Configurator(settings={'controller': controller}) as config:
            config.add_route('report.zip', '/report.zip')
            config.add_route('sensors', '/sensors')
            config.add_route('settings', '/settings')
            config.add_route('shutdown', '/shutdown')
            config.add_route('init_selftest', '/init_selftest')
            config.add_route('delete_report_data', '/delete_report_data')
            config.add_route('version', '/version')
            config.add_route('index', '/')

            static_path = get_resource_path('static')
            config.add_static_view(name='', path=str(static_path))

            config.scan(package='nah.server')
            app = config.make_wsgi_app()
        self.server = make_server('0.0.0.0', 8081, app)

        Thread.__init__(self, name='Endpoint Server')
        UIInterface.__init__(self, name, controller)

    def tick(self):
        pass

    def quit(self):
        """Signal shutdown to the server and wait until it is finished."""
        try:
            print(
                'Shutting down the server.'
                ' (This can take up to two minutes.'
                ' Sending it a request will cause it to quit immediately.)'
            )
        except BrokenPipeError:
            # This can happen when piping the output to a different program.
            pass
        self.server.shutdown()
        self.join()

    def run(self):
        self.server.serve_forever()


@view_config(
    route_name='sensors',
    renderer='json',
    request_method='GET',
)
def send_sensor_data(request: Request) -> dict:  # pylint: disable=unused-argument
    """Send current sensor data and extrapolations."""
    controller: ControllerThread = request.registry.settings['controller']

    sensors = {}

    if controller.gps_coords != (0, 0, 0):
        sensors['gps_coord'] = [
            controller.gps_coords.lon,
            controller.gps_coords.lat,
            controller.gps_coords.alt,
        ]
        sensors['gps_ts'] = controller.gps_timestamp

    if controller.gps_status == 'Okay':
        gps_status = 0  # No Error
    elif 'No Fix' in controller.gps_status:
        gps_status = 1  # No Fix
    elif 'Disconnected' in controller.gps_status:
        gps_status = 3  # Disconnected
    else:
        gps_status = 2  # Other Error
    sensors['gps_status'] = gps_status

    gps_extrap, speed_mph = controller.get_airplane_stats()
    if gps_extrap != (0, 0, 0):
        sensors['gps_extrap_coord'] = [
            gps_extrap.lon,
            gps_extrap.lat,
            gps_extrap.alt,
        ]
    sensors['speed'] = round(speed_mph, 2)

    gas_measurements = controller.rmld.measurements()
    sensors['gas_ppm'] = round(gas_measurements.max, 2)
    sensors['gas_ts'] = gas_measurements.time
    sensors['gas_status'] = rmld.translate_status(gas_measurements.status)
    sensors['gas_avg'] = gas_measurements.average
    sensors['gas_f1'] = round(gas_measurements.f1, 2)

    gas_extrap = controller.airplane.extrapolate(gas_measurements.time)
    if gas_extrap != (0, 0, 0):
        sensors['gas_extrap_coord'] = [
            gas_extrap.lon,
            gas_extrap.lat,
            gas_extrap.alt,
        ]

    sensors['rf1_m'] = round(controller.airplane.rangefinder_distance_m, 2)
    sensors['rf1_ts'] = controller.airplane.rangefinder_timestamp
    sensors['height_m'] = round(controller.airplane.height_above_land, 2)

    sensors['ts'] = time.time()

    return sensors


@view_config(
    route_name='settings',
    renderer='json',
)
def recv_settings_data(request: Request) -> dict:
    """Receive new (or updated?) settings at the settings endpoint."""
    controller: ControllerThread = request.registry.settings['controller']
    # TODO: figure out where the settings actually live within the controller.

    # POST - new data
    # PUT - update the complete set
    # PATCH - update selected fields
    if request.method == 'PATCH':
        try:
            new_settings = request.json_body
            print('ZZZ: New settings received:')
            print(new_settings)
            for key, value in new_settings.items():
                if key in controller.settings:
                    # TODO: value check
                    controller.settings[key] = value
                else:
                    ...  # TODO: These keys are silently ignored.
        except Exception as e:  # pylint: disable=invalid-name
            print(f'Failed with exception: {e!r}')
            raise
    # print('Leaving recv_settings_data...')
    return controller.settings


@view_config(
    route_name='report.zip',
    request_method='GET',
)
def get_report_zip(request: Request) -> FileResponse:
    """Generate and send report.zip"""
    controller: ControllerThread = request.registry.settings['controller']
    controller.runtime_logger.update()
    filename = Path('reports/report.zip')
    controller.report.generate(package_path=filename)
    return FileResponse(filename, request)


@view_config(route_name='shutdown')
def shutdown(request: Request) -> Response:  # pylint: disable=unused-argument
    """Request a shutdown in 3 seconds."""
    controller: ControllerThread = request.registry.settings['controller']
    controller.initiate_shutdown()
    shutdown_message = (
        b'<h1>Shutdown Initiated</h1><br>'
        b'Please wait a full minute before turning off the power.'
    )
    return Response(shutdown_message, status=202)  # 202: request Accepted


@view_config(route_name='init_selftest')
def init_selftest(request: Request) -> Response:
    """Initialize the RMLD Self-Test."""
    controller: ControllerThread = request.registry.settings['controller']
    controller.initiate_rmld_selftest()
    return Response(b'RMLD Self-Test Initialized.', status=202)  # 202: request Accepted


@view_config(route_name='delete_report_data')
def delete_report_data(request: Request) -> Response:
    """Request to permanently delete report data."""
    controller: ControllerThread = request.registry.settings['controller']
    controller.delete_report_data()
    return Response(b'Report data deleted.')


@view_config(
    route_name='version',
    renderer='json',
    request_method='GET',
)
def get_version(request: Request) -> dict:
    """Get the program version and pod identification information."""
    controller: ControllerThread = request.registry.settings['controller']
    runtime_hours = controller.runtime_logger.total_hours()
    pod_designation = nah_common.config['pod_designation']
    version_info = {
        'version': version,
        'pod_designation': pod_designation,
        'runtime_hours': runtime_hours,
        'ts': time.time(),
    }
    return version_info


@view_config(route_name='index')
def index_view(request) -> FileResponse:
    """Return the static index.html file."""
    index_path = get_resource_path('static/index.html')
    return FileResponse(index_path, request)


def get_resource_path(relative_path: Union[Path, str]) -> Path:
    """Get Path of relative_path resource file or directory relative to this package."""
    with importlib.resources.as_file(
        importlib.resources.files(__package__).joinpath(relative_path)
    ) as path:
        return Path(path)
