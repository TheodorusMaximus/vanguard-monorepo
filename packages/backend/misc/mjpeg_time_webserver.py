"""Create an MJPEG Server using JPEGs composed of timestamps."""

import datetime
from pathlib import Path
from threading import Thread, Event
import time
from typing import Optional

from PIL import Image, ImageDraw, ImageFont
import typer

from nah.tools.mjpeg_webserve import StreamingHandler, StreamingServer, output


FRAMERATE_PER_S = 30
FONT_SIZE = 150
WIDTH = 1920
HEIGHT = 1080


app = typer.Typer(
    no_args_is_help=False,
)

# Set the default drawing font for all new ImageDraw objects.
ImageDraw.ImageDraw.font = ImageFont.load_default(size=FONT_SIZE)


class TimestampImageGenerator(Thread):
    """Generate the timestamp images and write them to output."""

    def __init__(self):
        self._should_stop = Event()
        self._interval = 1 / FRAMERATE_PER_S
        self._next_time = time.time() + self._interval
        super().__init__(name='TimestampImageGeneratorThread', daemon=True)

    def run(self):
        try:
            while not self._should_stop.is_set():
                create_image(output, self._next_time)
                self._next_time += self._interval
                current_time = time.time()
                wait_time = self._next_time - current_time
                if wait_time > 0.0:
                    self._should_stop.wait(wait_time)
                else:
                    self._next_time = current_time
                    # print(f'missed time by {-wait_time} seconds!')
        except Exception as e:  # pylint: disable=broad-exception-caught
            print(f'Exception! {e!r}')
        finally:
            self._should_stop.set()

    def stop(self) -> None:
        """Stop and wait for this thread to complete."""
        self._should_stop.set()
        self.join()


def create_image(file, current_time: Optional[float] = None):
    """Create a JPEG with the given text and save it to file."""
    if current_time is None:
        current_time = time.time()
    unix_text = f'{current_time:0.03f}'
    readable_text = datetime.datetime.fromtimestamp(current_time).strftime("%H:%M:%S")
    text = f'{unix_text}\n{readable_text}'

    # Bing AI helped out with converting text to jpeg:
    image = Image.new('RGB', (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)

    # Display the unix timestamp centered on top with readable text underneath.
    _, _, text_width, text_height = draw.textbbox((0, 0), unix_text)
    text_x = (WIDTH - text_width) // 2
    text_y = (HEIGHT - text_height) // 2
    draw.multiline_text((text_x, text_y), text, fill='white')

    image.save(file, format='JPEG')


@app.command()
def serve():
    """Configure the pi camera, set up and run web server."""
    timestamp_generator_thread = TimestampImageGenerator()
    timestamp_generator_thread.start()
    try:
        address = ('', 8091)
        server_ = StreamingServer(address, StreamingHandler)
        print('Created web server on port 8091. Waiting for connections...')
        server_.serve_forever()
    except KeyboardInterrupt:
        print('Shutting down.')
    finally:
        timestamp_generator_thread.stop()


@app.command()
def test(file: Path = Path('test_image.jpg')) -> None:
    """Create a test image with the given name."""
    with open(file, 'wb') as output_file:
        create_image(output_file)


@app.callback(invoke_without_command=True)
def main(context: typer.Context) -> None:
    """Create timestamped images and serve them. Default command: serve"""
    if context.invoked_subcommand is None:
        serve()


if __name__ == '__main__':
    app()
