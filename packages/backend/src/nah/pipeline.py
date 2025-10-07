"""
Module to work with pipeline data and files.
"""

import logging
import math
from pathlib import Path
from threading import RLock
from typing import NamedTuple, Protocol, Union

from fastkml import kml, geometry
import geojson
from more_itertools import pairwise
from sympy.geometry import Segment, Line
from rtree import index

from . import common as nah_common
from .common import Coordinate3D, Coordinates, MercatorPoint, Meters
from .common import Radians

logger = logging.getLogger(__name__)


# Constants

# According to: https://en.wikipedia.org/wiki/Earth%27s_circumference
EARTH_CIRCUMFERENCE_AT_EQUATOR_M = 40_075_017

PIPELINE_CONFIG_FILENAME = 'pipeline.json'

# typing aliases begin


class NamedCoordinates(NamedTuple):
    """Coordinate set named from its KML Feature."""

    name: str
    coords: Coordinates


class IndexedCoordinate(NamedTuple):
    """Container for a minimum of a Coordinate and its index."""

    coord: Coordinate3D
    mercator_point: MercatorPoint
    index: int
    distance: Meters


class ReadableBinary(Protocol):  # pylint: disable=too-few-public-methods
    """Object that implements a read() method."""

    def read(self) -> bytes:
        """Generic read() method."""
        return b''


# typing aliases end


class PipelineError(Exception):
    """General error related to the pipeline submodule."""


# TODO: Remove?
class NoPipelineDataError(PipelineError):
    """An operation requiring pipeline data was attempted, but no data has been loaded."""


class NoPipelineSegmentFoundError(PipelineError):
    """A suitable pipeline segment wasn't found."""


class Pipeline:
    """Handles saving/loading of the Pipeline Data, as well as parsing."""

    def __init__(self) -> None:
        """Loads data that was already indexed, if any."""
        props = index.Property()
        props.variant = index.RT_Star
        self.index = index.Index(interleaved=True, property=props)
        self.props = props

        self._config = nah_common.Config(file_path=Path(PIPELINE_CONFIG_FILENAME))

        self.coords: Coordinates = []
        self.merc_points: list[MercatorPoint] = []

        self.lock = RLock()

    def load_from_config(self) -> None:
        """Load pipeline data from the NAH Config."""
        with self.lock:
            pipeline_line_string = self._config.get(
                'pipeline_line_string', geojson.LineString()
            )
            coords = [
                Coordinate3D(lon, lat, alt)
                for (lon, lat, alt) in pipeline_line_string['coordinates']
            ]
            if coords:
                min_lon = float('infinity')
                max_lon = float('-infinity')
                min_lat = float('infinity')
                max_lat = float('-infinity')
                for lon, lat, _alt in coords:
                    min_lon = min(lon, min_lon)
                    max_lon = max(lon, max_lon)
                    min_lat = min(lat, min_lat)
                    max_lat = max(lat, max_lat)
                logger.info(
                    'Loaded a pipeline within boundaries (lon=%f, lat=%f) to (lon=%f, lat=%f)',
                    min_lon,
                    min_lat,
                    max_lon,
                    max_lat,
                )
            self._set_coords(coords)

    def save_to_config(self) -> None:
        """Save currently loaded pipeline to the NAH Config."""
        with self.lock:
            pipeline_line_string = geojson.LineString(self.coords)
            self._config['pipeline_line_string'] = pipeline_line_string

    def _set_coords(self, coords: Coordinates) -> None:
        """Set coords, get associated mercator points, and rebuild the index."""
        with self.lock:
            self.coords = coords
            self.merc_points = [coord.to_mercator_point() for coord in coords]
            self._reload_index()

    def clear(self) -> None:
        """Clear the pipeline data from the pod.

        Note: Also clears the pipeline data in config.
        """
        # If saving to config is not desired, call self._set_coords([])
        with self.lock:
            self.coords = []
            self.merc_points = []
            self._reload_index()
            self.save_to_config()

    def _reload_index(self) -> None:
        """Reload the pipeline data index."""
        with self.lock:
            self.index.close()
            self.index = index.Index(interleaved=True, properties=self.props)
            for idx, points in enumerate(pairwise(self.merc_points)):
                self.index.insert(idx, bounding_box(*points), obj=points)

    def parse_kml(self, file_obj: Union[bytes, ReadableBinary]) -> None:
        """Parse a KML file for the pipeline information.

        Raises a ValueError if there are no datasets in the KML file.
        """
        try:
            doc_bytes = file_obj.read()
        except AttributeError:
            doc_bytes = file_obj
        k = kml.KML()
        k.from_string(doc_bytes)
        named_coords = self._find_coords(k)
        if named_coords:
            for name, _coords in named_coords[1:]:
                logger.warning('Parse KML Warning - Ignoring coordinate set "%s".', name)
            name, coords = named_coords[0]
            self._set_coords(coords)
        else:
            raise ValueError('No coordinate sets found.')

    def _find_coords(
        self,
        parent: Union[kml.KML, kml.Document, kml.Folder],
    ) -> list[NamedCoordinates]:
        """Search KML, Document, and Folder types for Geometry Placemarks."""
        named_coords = []
        for child in parent.features():
            if isinstance(child, (kml.Document, kml.Folder)):
                named_coords.extend(self._find_coords(child))
            elif isinstance(child, kml.Placemark) and hasattr(child, 'geometry'):
                named_coords.extend(self._find_coords_geometry(child.name, child.geometry))
            else:
                logger.warning('KML Parse Error - Instance not handled: %s', child)
        return named_coords

    def _find_coords_geometry(self, name: str, geo: kml.Geometry) -> list[NamedCoordinates]:
        """Parse the Geometry for coordinates."""
        logger.debug('Parsing Geometry %s from feature %s', type(geo), name)
        if isinstance(geo, (geometry.LineString,)):
            coords = []
            for geo_coord in geo.coords:
                new_coord = Coordinate3D(lon=geo_coord[0], lat=geo_coord[1], alt=geo_coord[2])
                coords.append(new_coord)
            return [NamedCoordinates(name=name, coords=coords)]
        logger.warning('Parse KML Warning - Ignored %s %s.', type(geo), name)
        return []

    @staticmethod
    def rough_bounding_box(
        coord: Coordinate3D, radius: float
    ) -> tuple[MercatorPoint, tuple[MercatorPoint, MercatorPoint]]:
        """Create a bounding box that encompasses a circle with radius meters.

        Returns: Tuple with MercatorPoint of coord and bounding box.
        """
        x = math.radians(coord.lon)
        dx = (2 * math.pi / EARTH_CIRCUMFERENCE_AT_EQUATOR_M) * radius

        # Actual delta is smaller; the average earth circumference from pole to
        # pole is slightly smaller.
        delta_lat = (360 / EARTH_CIRCUMFERENCE_AT_EQUATOR_M) * radius
        y = math.log(math.tan(math.pi * (1 / 4 + coord.lat / 360)))
        dy = math.log(math.tan(math.pi * (1 / 4 + (coord.lat + delta_lat) / 360))) - y

        point = MercatorPoint(x=x, y=y, alt=coord.alt)
        ll = MercatorPoint(x=x-dx, y=y-dy, alt=coord.alt)
        ur = MercatorPoint(x=x+dx, y=y+dy, alt=coord.alt)
        return (point, (ll, ur))

    def intersection(
        self, point1: MercatorPoint, point2: MercatorPoint
    ) -> list[tuple[MercatorPoint, MercatorPoint]]:
        """Find line segments that intersect with the bounding box of the given points."""
        bbox = bounding_box(point1, point2)
        return list(self.index.intersection(bbox, objects='raw'))

    def find_crossings(self, coord: Coordinate3D, heading: Radians) -> list[Coordinate3D]:
        """Find coords that cross the pipeline from coord in the direction of heading."""
        crossings: list[Coordinate3D] = []
        # TODO: Give a more accurate radius based on airplane height. 150m
        # allows for an alt above ground of approx. 400m.
        main_point, box = self.rough_bounding_box(coord, 150)
        point_pairs = self.intersection(*box)

        direction_left = heading - math.pi / 2
        try:
            line = Line(main_point.xy, slope=1/math.tan(direction_left))
        except ZeroDivisionError:
            line = Line(main_point.xy, slope=float('inf'))

        for point_pair in point_pairs:
            segment = Segment(point_pair[0].xy, point_pair[1].xy)
            points = line.intersection(segment)
            for point in points:
                if isinstance(point, Segment):
                    # This seems to happen when the given coordinates are nearly the same.
                    logger.debug(
                        'Segment resulted from intersection: %s, (c1: %s, c2: %s)', point, *box
                    )
                    crossings.append(MercatorPoint(*point.midpoint).to_coordinate())
                elif isinstance(point, Line):
                    # TODO: Not sure if this happens or not.
                    # This seems to happen when the given coordinates are nearly the same.
                    logger.debug(
                        'Line resulted from intersection: %s, (c1: %s, c2: %s)', point, *box
                    )
                    crossings.append(MercatorPoint(*point.midpoint).to_coordinate())
                else:
                    crossings.append(MercatorPoint(*point).to_coordinate())
        return crossings


def bounding_box(point1: MercatorPoint, point2: MercatorPoint) -> tuple[float, float, float, float]:
    """Return an interleaved bounding box from two mercator points for use in an RTree."""
    return (
        min(point1.x, point2.x),
        min(point1.y, point2.y),
        max(point1.x, point2.x),
        max(point1.y, point2.y),
    )


def sample_pipeline_class_usage():
    '''Dev function for the pipeline class.'''
    # pylint: disable=import-outside-toplevel
    # from pprint import pprint
    # pylint: enable=import-outside-toplevel

    output_dir = Path('logs')
    output_dir.mkdir(exist_ok=True)

    log_file = output_dir / 'pipeline.txt'
    LOG_FORMAT = '%(asctime)s %(levelname)s: %(message)s'  # pylint: disable=invalid-name
    logging.basicConfig(filename=log_file, format=LOG_FORMAT, level=logging.DEBUG)
    logger.info('Running %s directly.', __file__)

    try:
        pipeline = Pipeline()
        with open(Path('extras/pipeline.kml'), 'rb') as file:
            pipeline.parse_kml(file)
        pipeline.save_to_config()

        # NOTE: Pipeline coords_by_distance and find_line_segment methods have been removed.

        # A point SSW of the pipeline about 100 ft (~29.58m).
        # Nearest vertex is index 0: 201.94 m at a heading of 98.14 deg.
        # target_coord = Coordinate3D(lon=-94.000887, lat=45.238213, alt=0)

        # distances = pipeline.coords_by_distance(target_coord)
        # print(f'Nearest coord and distance: {distances[0]}')
        # print('All distances:')
        # pprint(distances)

        # target_bearing = 98.67
        # nearest_segment = pipeline.find_line_segment(target_coord, math.radians(target_bearing))
        # print(f'Nearest segment to {target_coord}, bearing {target_bearing} deg: {nearest_segment}')
        # print(
        #     f'Segment Indices:'
        #     f' {pipeline.coords.index(nearest_segment[0])},'
        #     f' {pipeline.coords.index(nearest_segment[1])}'
        # )

        # NOTE: Pipeline find_crossing method's arguments have changed in a previous commit.

        # laser_endpoints = (
        #     Coordinate3D(lon=-93.86835791143741, lat=45.26653233690393, alt=0.0),
        #     Coordinate3D(lon=-93.86779164333055, lat=45.2665930760885, alt=0.0),
        # )
        # # Expected Crossings (roughly according to Google Earth Pins):
        # # - Lon: -93.868091 Lat: 45.266561
        # crossings = pipeline.find_crossings(*laser_endpoints)
        # print(f'Possible Crossings (1 Exp): {crossings}')

        # laser_endpoints = (
        #     Coordinate3D(lon=-93.87669362774949, lat=45.24010205213203, alt=0.0),
        #     Coordinate3D(lon=-93.87725087784108, lat=45.23977532619013, alt=0.0),
        # )
        # # Expected Crossings (roughly according to Google Earth Pins):
        # # - Lon: -93.877143 Lat: 45.239838
        # # - Lon: -93.876895 Lat: 45.239984
        # crossings = pipeline.find_crossings(*laser_endpoints)
        # print(f'Possible Crossings (2 Exp): {crossings}')

        if False:  # pylint: disable=using-constant-test
            print('Clearing pipeline data...')
            pipeline.clear()
            # crossings = pipeline.find_crossings(*laser_endpoints)
            # print(f'Possible Crossings (0 Exp): {crossings}')

    except Exception as e:  # pylint: disable=invalid-name
        print(f'Exception raised: {e!r}')
        logger.exception('test_pipeline_class exception')
        raise


if __name__ == '__main__':
    sample_pipeline_class_usage()
