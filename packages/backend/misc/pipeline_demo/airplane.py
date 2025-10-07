import itertools
import math
from pathlib import Path
import sys
from typing import NamedTuple

from haversine import haversine, Unit
import pygame
import pygame.freetype
import pygame.locals as pl
import typer


class Coordinate(NamedTuple):
    lon: float
    lat: float

class VertexStats(NamedTuple):
    coord: Coordinate
    dist: float
    bearing: float


FPS = 30

VIEW_WIDTH = 640
VIEW_HEIGHT = 640

STATS_HEIGHT = 230

SCREEN_WIDTH = VIEW_WIDTH
SCREEN_HEIGHT = VIEW_HEIGHT + STATS_HEIGHT

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED = (255, 0, 0)
BLUE = (0, 0, 255)
LIGHT_BLUE = (0, 192, 255)
LIGHT_LIGHT_GREEN = (224, 255, 224)
LIGHT_BROWN = (255, 224, 192)

MODE_AUTO_PILOT = 'auto'
MODE_MANUAL = 'manual'
MODE_CRUISE = 'cruise'

TEST_PIPELINE = [
    Coordinate(-93.839, 45.352),
    Coordinate(-93.875, 45.341),
    Coordinate(-93.920, 45.309),
    Coordinate(-93.991, 45.235),
]


class Airplane(pygame.sprite.Sprite):
    def __init__(self, bounds: pygame.FRect):
        super().__init__()
        self.image = pygame.image.load(Path(__file__).parent / 'airplane.png').convert()
        self.image.set_alpha(255)
        self.image.set_colorkey(BLUE)
        self.image = pygame.transform.rotate(self.image, -90)
        self.angle = 45

        self.bounds = bounds

        self.mode = MODE_CRUISE

        # 10 seconds from corner to corner
        self.speed_step = math.sqrt(bounds.width**2 + bounds.height**2) / 10.0 / FPS
        self.speed = self.speed_step
        self.coord_x = bounds.centerx
        self.coord_y = bounds.centery

    def toggle_mode(self) -> None:
        if self.mode == MODE_CRUISE:
            self.mode = MODE_MANUAL
        elif self.mode == MODE_MANUAL:
            self.mode = MODE_CRUISE

    def key_up(self) -> None:
        if self.mode == MODE_CRUISE:
            self.speed *= 1.1
        elif self.mode == MODE_MANUAL:
            self.advance(self.speed)

    def key_down(self) -> None:
        if self.mode == MODE_CRUISE:
            self.speed /= 1.1
        elif self.mode == MODE_MANUAL:
            self.advance(-self.speed)

    def adjust_angle(self, amount: float) -> None:
        self.angle += amount
        if self.angle > 180:
            self.angle -= 360
        if self.angle <= -180:
            self.angle += 360

    def update(self) -> None:
        if self.mode in (MODE_CRUISE, MODE_AUTO_PILOT):
            self.advance(self.speed)

    def advance(self, speed: float) -> None:
        """Advance the plane one step by the provided speed parameter."""
        angle_degs = math.radians(self.angle)

        self.coord_x += speed * math.cos(angle_degs)
        if self.coord_x > self.bounds.right:
            self.coord_x = self.bounds.left
        elif self.coord_x < self.bounds.left:
            self.coord_x = self.bounds.right

        self.coord_y += speed * math.sin(angle_degs)
        if self.coord_y < self.bounds.bottom:
            self.coord_y = self.bounds.top
        elif self.coord_y > self.bounds.top:
            self.coord_y = self.bounds.bottom

    def draw(self, surface: pygame.Surface, coord: Coordinate) -> None:
        rotated_image = pygame.transform.rotate(self.image, self.angle)
        rot_img_rect = rotated_image.get_rect()
        rot_img_rect.center = coord
        surface.blit(rotated_image, rot_img_rect)


class MainView:
    """Convert the pipeline into a surface for the main view. Do the coordinate transformations."""
    def __init__(self, pipeline_coords, border_px: int = 20):
        self.pipeline_coords = pipeline_coords
        min_x = min(coord[0] for coord in pipeline_coords)
        max_x = max(coord[0] for coord in pipeline_coords)
        min_y = min(coord[1] for coord in pipeline_coords)
        max_y = max(coord[1] for coord in pipeline_coords)
        self.pipeline_bounds = pygame.FRect(min_x, min_y, max_x - min_x, max_y - min_y)
        del min_x, max_x, min_y, max_y

        height_ratio = self.pipeline_bounds.height / self.pipeline_bounds.width
        # TODO: The view height ratio must also be considered here if the view isn't a square.
        #view_height_ratio = VIEW_HEIGHT / VIEW_WIDTH
        if height_ratio > 1:
            # Tall data
            start_y = border_px
            height_px = VIEW_HEIGHT - 2 * border_px
            width_px = height_px / height_ratio
            start_x = VIEW_WIDTH / 2 - width_px / 2
        else:
            # Wide data
            start_x = border_px
            width_px = VIEW_WIDTH - 2 * border_px
            height_px = width_px * height_ratio
            start_y = VIEW_HEIGHT / 2 - height_px / 2
        self.border_size_px = border_px
        self.pipeline_view_bounds = pygame.FRect(start_x, start_y, width_px, height_px)

        self.pipeline_view_coords = list(itertools.starmap(self.view_coord, pipeline_coords))

        self.view_surface = pygame.Surface((VIEW_WIDTH, VIEW_HEIGHT))
        self.view_surface.fill(LIGHT_LIGHT_GREEN)
        pygame.draw.lines(
            self.view_surface, BLACK, closed=False, points=self.pipeline_view_coords, width=1)

    def draw(self, surface: pygame.Surface) -> None:
        surface.blit(self.view_surface, (0, 0))

    def view_coord(self, coord_x: float, coord_y: float) -> Coordinate:
        """Transform an earth coordinate into its view coordinate."""
        view_x = ((self.pipeline_view_bounds.width / self.pipeline_bounds.width)
                  * (coord_x - self.pipeline_bounds.left) + self.pipeline_view_bounds.left)
        view_y = ((self.pipeline_view_bounds.height / self.pipeline_bounds.height)
                  * (self.pipeline_bounds.bottom - coord_y) + self.pipeline_view_bounds.top)
        return Coordinate(view_x, view_y)

    def earth_coord(self, coord_x: float, coord_y: float) -> Coordinate:
        """Transform a view coordinate into its earth coordinate."""
        earth_x = ((self.pipeline_bounds.width / self.pipeline_view_bounds.width)
                   * (coord_x - self.pipeline_view_bounds.left)
                   + self.pipeline_bounds.left)
        earth_y = (self.pipeline_bounds.bottom
                   - (self.pipeline_bounds.height / self.pipeline_view_bounds.height)
                   * (coord_y - self.pipeline_view_bounds.top))
        return Coordinate(earth_x, earth_y)

    def get_view_earth_bounds(self) -> pygame.FRect:
        """Get a Earth Coordinates for the current view."""
        tl = self.earth_coord(0, 0)
        br = self.earth_coord(VIEW_WIDTH, VIEW_HEIGHT)
        return pygame.FRect(tl.lon, tl.lat, br.lon - tl.lon, br.lat - tl.lat)


class LaserView:
    """Holds and draws the back view of the laser and pipeline."""
    def __init__(self) -> None:
        self.image = pygame.image.load(Path(__file__).parent / 'backview.png').convert()
        self.image.set_alpha(255)
        self.image.set_colorkey(BLUE)

    def draw(self, surface: pygame.Surface, angle: float) -> None:
        surface.blit(self.image, (0, 0))
        laser_start = (115, 14)
        horizontal_offset = 200 * math.tan(math.radians(angle))
        laser_end = (laser_start[0] + horizontal_offset, laser_start[1] + 200)
        pygame.draw.line(surface, RED, laser_start, laser_end, width=2)


class Pipeline:
    """Algorithms related to working with the pipeline."""
    def __init__(self, pipeline_coords: list[Coordinate]) -> None:
        self.pipeline = pipeline_coords

    def find_nearest_vertex(self, coord: Coordinate) -> VertexStats:
        """Returns the nearest pipeline vertex and the distance to it."""
        min_distance_squared = float('infinity')
        nearest_vertex = Coordinate(0.0, 0.0)
        for (lon,lat) in self.pipeline:
            distance_squared = (coord.lon - lon)**2 + (coord.lat - lat)**2
            if distance_squared < min_distance_squared:
                min_distance_squared = distance_squared
                nearest_vertex = Coordinate(lon, lat)
        direction = math.degrees(
            math.atan2(nearest_vertex.lat - coord.lat, nearest_vertex.lon - coord.lon))
        distance = haversine(
            (coord.lat, coord.lon), (nearest_vertex.lat, nearest_vertex.lon), unit=Unit.METERS)
        return VertexStats(
            coord=nearest_vertex,
            dist=distance,
            bearing=direction
            )


def update_stats(
        surface: pygame.Surface,
        airplane: Airplane,
        vertex_stats: VertexStats) -> None:
    size = 14
    font = pygame.freetype.Font(None, size)
    line = 0
    font.render_to(surface, (3, 3 + (size+3)*line),
                   f'Speed: {airplane.speed:0.3e}', WHITE)
    line += 1
    font.render_to(surface, (3, 3 + (size+3)*line),
                   f'Coord: {airplane.coord_x:0.5f}, {airplane.coord_y:0.5f}', WHITE)
    line += 1
    font.render_to(surface, (3, 3 + (size+3)*line),
                   f'Angle: {airplane.angle:0.1f}', WHITE)
    line += 1
    font.render_to(surface, (3, 3 + (size+3)*line),
                   f'Nearest Vertex: ({vertex_stats.coord.lon:0.5f}, {vertex_stats.coord.lat:0.5f})'
                   , LIGHT_BLUE)
    line += 1
    # TODO: Display this in meters.
    font.render_to(surface, (3, 3 + (size+3)*line),
                   f'Nearest Vertex Distance:'
                   f' {vertex_stats.dist:0.1f}m', LIGHT_BLUE)
    line += 1
    bearing = (90 - vertex_stats.bearing) % 360
    font.render_to(surface, (3, 3 + (size+3)*line),
                   f'Nearest Vertex Bearing:'
                   f' {bearing:0.1f}deg', LIGHT_BLUE)


def pipeline_demo(colemak: bool = True) -> None:
    """ A simple airplane 'game' that will show helpful things like the nearest
    point to a pipeline and desired laser angle data.
    """
    #pylint: disable=no-member
    pygame.init()
    if colemak:
        KEY_RIGHT = pl.K_s  # pylint: disable=invalid-name
        KEY_DOWN = pl.K_r  # pylint: disable=invalid-name
    else:
        KEY_RIGHT = pl.K_d  # pylint: disable=invalid-name
        KEY_DOWN = pl.K_s  # pylint: disable=invalid-name

    display_surface = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    pygame.display.set_caption('Laser Tracking Demo')

    main_view = MainView(TEST_PIPELINE, border_px=70)
    laser_view = LaserView()

    airplane = Airplane(main_view.get_view_earth_bounds().scale_by(1.1))
    pipeline = Pipeline(TEST_PIPELINE)

    angle = 0
    angle_delta = 1.6

    view_surface = pygame.Surface((VIEW_WIDTH, VIEW_HEIGHT))
    stats_surface = pygame.Surface((VIEW_WIDTH, STATS_HEIGHT))
    laser_view_surface = pygame.Surface(laser_view.image.get_rect().bottomright)
    laser_surface_start_x = SCREEN_WIDTH - laser_view.image.get_rect().right

    frames_per_sec = pygame.time.Clock()

    while True:
        for event in pygame.event.get():
            if event.type == pl.QUIT:
                pygame.quit()
                sys.exit()
            if event.type == pl.KEYDOWN:
                if event.key == pl.K_SPACE:
                    airplane.toggle_mode()

        keys = pygame.key.get_pressed()
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            airplane.adjust_angle(1)
        if keys[pygame.K_RIGHT] or keys[KEY_RIGHT]:
            airplane.adjust_angle(-1)
        if keys[pygame.K_UP] or keys[pygame.K_w]:
            airplane.key_up()
        if keys[pygame.K_DOWN] or keys[KEY_DOWN]:
            airplane.key_down()
        if keys[pygame.K_ESCAPE]:
            pygame.quit()
            sys.exit()

        airplane.update()
        vertex_stats = pipeline.find_nearest_vertex(Coordinate(airplane.coord_x, airplane.coord_y))

        angle += angle_delta
        if angle <= -20 or angle >= 20:
            angle_delta *= -1

        # These are blitted on now, but each one is actually drawn later and finalized in update().
        display_surface.blit(view_surface, (0, 0))
        display_surface.blit(stats_surface, (0, VIEW_HEIGHT))

        stats_surface.fill(BLACK)
        update_stats(stats_surface, airplane, vertex_stats)
        stats_surface.blit(laser_view_surface, (laser_surface_start_x, 0))

        laser_view_surface.fill(LIGHT_BLUE)
        laser_view.draw(laser_view_surface, angle)

        main_view.draw(view_surface)
        # TODO: This is still a hack. The airplane should probably be drawn in main_view.draw().
        airplane_view_coord = main_view.view_coord(airplane.coord_x, airplane.coord_y)
        airplane.draw(view_surface, airplane_view_coord)
        pygame.draw.line(view_surface, LIGHT_BLUE,
                         airplane_view_coord,
                         main_view.view_coord(*vertex_stats.coord),
                         width=2)

        pygame.display.update()
        frames_per_sec.tick(FPS)
    # pylint: enable=no-member


if __name__ == '__main__':
    typer.run(pipeline_demo)
