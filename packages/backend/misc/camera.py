"""
Obtain a camera device and obtain video and pictures from it.
"""
import io
import logging
import threading

from picamera2 import Picamera2
from picamera2.previews import NullPreview
from PIL.Image import Image


logger = logging.getLogger(__name__)


class Camera:
    """
    Interface to the Camera/Webcam.

    Able to preview using a low picture quality and still take high quality pictures.
    """
    # Reference capture_image_full_res.py example.
    def __init__(self, preview_size:tuple[int, int]) -> None:
        self.picam2 = picam2 = Picamera2()
        self.preview = WebPreview(width=preview_size[0], height=preview_size[1])
        picam2.start_preview(self.preview)

        self.preview_config = picam2.create_preview_configuration(
                main={'size': preview_size})
        self.still_config = picam2.create_still_configuration(main={'size': (2028, 1520)})

        picam2.configure(self.preview_config)
        picam2.start()
        while self.preview is None:
            # TODO: Timeout after so long?
            pass

    def get_preview(self, wait_for_fresh=False) -> bytes:
        """Grabs and returns the latest preview frame as GIF data."""
        while wait_for_fresh and not self.preview.fresh_preview:
            pass  # NOP - fresh image not ready yet.
        image = self.preview.image
        with io.BytesIO() as bio:
            image.save(bio, "GIF")
            image_data = bio.getvalue()
        return image_data

    def get_still(self) -> bytes:
        """Grabs and returns a full still as GIF data."""
        image = self.picam2.switch_mode_and_capture_image(self.still_config)
        with io.BytesIO() as bio:
            image.save(bio, "GIF")
            image_data = bio.getvalue()
        return image_data

    def stop(self) -> None:
        """Close the camera and stop associated threads."""
        try:
            self.preview.stop()
            self.picam2.close()
        except RuntimeError:
            logger.exception('Failed to close the camera.')


class WebPreview(NullPreview):
    """Hold on to the preview image locally"""
    def __init__(self, x=None, y=None, width=None, height=None):
        self.image_lock = threading.Lock()
        self._image = None
        self.fresh_preview = False

        super().__init__(x, y, width, height)

    def handle_request(self, picam2: Picamera2) -> None:
        """Handle requests"""
        completed_request = picam2.process_requests()
        if not completed_request:
            return

        image = completed_request.make_image("main")
        completed_request.release()

        with self.image_lock:
            self.fresh_preview = True
            self._image = image

    @property
    def image(self) -> Image:
        """Get stored image"""
        with self.image_lock:
            self.fresh_preview = False
            return self._image


def test():
    # pylint: disable=W,C,R
    """Test Function"""
    from time import time

    import PySimpleGUIWeb as sg
    USING_PSG_WEB = sg.name == 'PySimpleGUIWeb'

    SIZE = (640, 480)

    layout = [
        [sg.Image(background_color='green', size=SIZE, key='-IMAGE-'), sg.Image(background_color='red', size=SIZE, key='-STILL-')],
        [sg.Button('Still')],
        [sg.Text(key='-TIME-')],
        [sg.Text(key='-STILL-TIME-')],
        [sg.Button('Quit')],
    ]

    web_args = {}
    if USING_PSG_WEB:
        web_args['web_port'] = 8081
    window = sg.Window('Test Capture', layout=layout, **web_args)

    camera = Camera(preview_size=SIZE)

    last_time = time()

    while True:
        new_frame_time = time()
        diff = new_frame_time - last_time
        last_time = new_frame_time

        event, values = window.read(timeout=10)
        if event in ('Quit', sg.WIN_CLOSED):
            break
        if event == 'Still':
            print('Starting Still Capture')
            still_gif = camera.get_still()
            window['-STILL-'].update(data=still_gif)
            still_text = f'Still Time: {round(time() - new_frame_time, 2)} s'
            window['-STILL-TIME-'].update(still_text)
            print(still_text)

        image_data = camera.get_preview(wait_for_fresh=False)
        window['-IMAGE-'].update(data=image_data)
        window['-TIME-'].update(f'Frame Time: {round(diff, 2)} s')

    camera.stop()
    window.close()

    print('test app finished')
    # pylint: enable=W,C,R


if __name__ == '__main__':
    test()
