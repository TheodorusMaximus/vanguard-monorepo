#!/usr/bin/python3
"""Create a MJPEG web server that can also buffer a minute's worth of frames."""

# Core MJPEG Server functionality copied from the picamera2 examples:
# https://github.com/raspberrypi/picamera2/tree/main/examples/mjpeg_server_2.py

# NOTE: needs simplejpeg to be installed (pip3 install simplejpeg).

# NOTE: Output video.h264 can be put in an MP4 container with the following
#       command:
#
#       ffmpeg -framerate 30 -i video.h264 -c:v copy output.mp4

# NOTE: Output video.h264 can also be put in an MP4 using the moviepy package.
#       (Microsoft Copilot AI code. Untested.)
#
# from moviepy.editor import VideoFileClip
#
# clip = VideoFileClip("video.h264")
# clip.write_videofile("output.mp4", codec="libx264")

from collections import deque
from http import server
import io
import logging
from pathlib import Path
import re
import socketserver
import sys
from threading import Condition
import time
import zipfile

try:
    from nah.__about__ import version
except ImportError:
    version = 'Stand-alone development'


FRAMERATE_PER_S = 30
BUFFER_SIZE = FRAMERATE_PER_S * 60
ENABLE_DUMP = False


PAGE = """\
<html>
    <head>
        <title>picamera2 MJPEG streaming demo</title>
        <style>
            html, body {
                height: 100%;
                margin: 0;
                display: flex;
                justify-content: center;
                align-items: center;
            }
            h1 {
                text-align: center;
            }
            img {
                max-height: 100%; /* Ensure image does not exceed viewport width */
                width: auto; /* Maintain original aspect ratio */
                display: block; /* Ensure the image is treated as a block element */
            }
        </style>
    </head>
    <body>
        <img src="stream.mjpg" alt="MJPEG Stream" />
    </body>
</html>
"""
ENCODED_PAGE = PAGE.encode('utf-8')


class StreamingOutput(io.BufferedIOBase):
    """Temporary JPEG storage, including a circular buffer with time-based lookup."""

    def __init__(self):
        self.condition = Condition()
        self.circular_buffer = deque([], maxlen=BUFFER_SIZE)
        self.frame: bytes = b''

    def write(self, buf: bytes) -> int:  # type: ignore
        now = time.time()
        with self.condition:
            self.frame = buf
            self.circular_buffer.appendleft((now, buf))
            self.condition.notify_all()
        return len(buf)

    def get_from_timestamp(self, timestamp):
        """Find and return the image just before or at timestamp."""
        with self.condition:
            for i, ts_frame in enumerate(self.circular_buffer):
                if ts_frame[0] <= timestamp:
                    break
            else:
                if ts_frame[0] - timestamp > 5:  # type: ignore
                    raise ValueError('timestamp is too far out of range')
            # pylint: disable=undefined-loop-variable
            return self.circular_buffer[i][1]  # type: ignore
            # pylint: enable=undefined-loop-variable

    def get_by_offset(self, offset):
        """Find and return the image based on an offset from the current time."""
        if offset > 0:
            raise ValueError('offset must be non-positive (ie: in the past)')
        current_time = time.time()
        return self.get_from_timestamp(current_time + offset)

    def dump_buffer(self):
        """Dump the buffer into a local file."""
        with zipfile.ZipFile('/home/nick/vanguard/buffer.zip', 'w', compresslevel=5) as zf:
            with self.condition:
                for ts, buf in self.circular_buffer:
                    zf.writestr(f'{str(round(ts, 3)).replace(".", "_")}.jpg', buf, compresslevel=5)


output = StreamingOutput()

picam2 = None
file_output_class = None
video_encoder_class = None
video_encoder = None
saving_video: bool = False


class StreamingHandler(server.BaseHTTPRequestHandler):
    """Handle MJPEG Streaming as well as miscellaneous requests."""

    def do_GET(self):  # pylint: disable=invalid-name
        """Handle GET requests."""
        parts = self.path.split('?', maxsplit=1)
        path = parts[0]
        query = parts[1] if parts[1:] else ''
        if path == '/':
            self.send_response(301)
            self.send_header('Location', '/index.html')
            self.end_headers()
        elif path == '/index.html':
            content = ENCODED_PAGE
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        elif path == '/stream.mjpg':
            self.send_response(200)
            self.send_header('Age', str(0))
            self.send_header('Cache-Control', 'no-cache, private')
            self.send_header('Pragma', 'no-cache')
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=FRAME')
            self.end_headers()
            try:
                while True:
                    with output.condition:
                        output.condition.wait()
                        frame = output.frame
                    self.wfile.write(b'--FRAME\r\n')
                    self.send_header('Content-Type', 'image/jpeg')
                    self.send_header('Content-Length', str(len(frame)))
                    self.end_headers()
                    self.wfile.write(frame)
                    self.wfile.write(b'\r\n')
            except Exception as e:  # pylint: disable=broad-exception-caught
                logging.warning('Removed streaming client %s: %s', self.client_address, str(e))
        elif path == '/camera.jpg':
            frame = None
            try:
                if 'ts' in query:
                    if match := re.search(r'ts\=([1-9]\d*\.\d*|0?\.\d*|[1-9]\d*|0)', query):
                        timestamp = float(match.group(1))
                        frame = output.get_from_timestamp(timestamp)
                    else:
                        raise ValueError('ts parameter failed to match pattern')
                elif 'offset' in query:
                    if match := re.search(r'offset\=(-?([1-9]\d*\.\d*|0?\.\d*|[1-9]\d*|0))', query):
                        offset = float(match.group(1))
                        frame = output.get_by_offset(offset)
                    else:
                        raise ValueError('offset parameter failed to match pattern')
                else:
                    with output.condition:
                        frame = output.frame
            except ValueError as e:
                self.send_error(400, str(e))
            else:
                self.send_response(200)
                self.send_header('Content-Type', 'image/jpeg')
                self.send_header('Content-Length', str(len(frame)))
                self.end_headers()
                self.wfile.write(frame)
                if ENABLE_DUMP and 'dump' in query:
                    output.dump_buffer()
        elif path == '/video':
            download_video = False
            try:
                if picam2 is None or file_output_class is None or video_encoder_class is None:
                    raise ValueError('Saving video not available')
                global saving_video, video_encoder
                if 'start' in query and not saving_video:
                    print('Starting video recording.')
                    video_encoder = video_encoder_class()
                    video_encoder.output = file_output_class('video.h264')
                    picam2.start_encoder(video_encoder, name='main')
                    saving_video = True
                elif 'stop' in query and saving_video:
                    print('Stopping video recording.')
                    picam2.stop_encoder(video_encoder)
                    saving_video = False
                elif 'download' in query and not saving_video:
                    print('Sending video to user.')
                    download_video = True
                elif 'delete' in query and not saving_video:
                    print('Attempting to delete video.')
                    video_path = Path('video.h264')
                    if video_path.exists():
                        video_path.unlink()
                else:
                    raise ValueError(
                        f'Command failed - video is currently {"" if saving_video else "not"} recording'
                    )
            except ValueError as e:
                self.send_error(400, str(e))
            else:
                if download_video:
                    try:
                        with open('video.h264', 'rb') as f:
                            self.send_response(200)
                            self.send_header('Content-Type', 'video/H264')
                            self.send_header('Content-Disposition', 'attachment; filename="video.h264"')
                            f.seek(0, 2)
                            filesize = f.tell()
                            f.seek(0)
                            self.send_header('Content-Length', str(filesize))
                            self.end_headers()
                            chunk_size = 64 * 1024  # 64KB
                            while True:
                                chunk = f.read(chunk_size)
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                    except FileNotFoundError:
                        self.send_error(404, 'video.h264 not found')
                else:
                    content = '<h1>Command accepted!</h1>'.encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html')
                    self.send_header('Content-Length', str(len(content)))
                    self.end_headers()
                    self.wfile.write(content)
        elif path == '/version':
            content = f'{{"version": "{version}", "ts": {time.time()}}}'.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        else:
            self.send_error(404)
            self.end_headers()

    def end_headers(self):
        """Allow CORS."""
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()


class StreamingServer(socketserver.ThreadingMixIn, server.HTTPServer):
    """HTTP Server settings for streaming."""

    allow_reuse_address = True
    daemon_threads = True


def main():
    """Configure the pi camera, set up and run web server."""
    # pylint: disable=import-outside-toplevel
    from pprint import pprint

    try:
        from picamera2 import Picamera2
        from picamera2.encoders import JpegEncoder, MJPEGEncoder, H264Encoder
        from picamera2.outputs import FileOutput
    except ImportError:
        print('Error: picamera2 library missing. Must be run on a Raspberry Pi.', file=sys.stderr)
        return
    # pylint: enable=import-outside-toplevel

    global picam2, video_encoder, video_encoder_class, file_output_class

    picam2 = Picamera2()
    camera_info = Picamera2.global_camera_info()

    print('Picamera2.global_camera_info():')
    pprint(camera_info)
    # Example of info from my desktop I2C camera and a USB Webcam (by Anker):
    # [{'Id': '/base/soc/i2c0mux/i2c@1/ov5647@36',
    #   'Location': 2,
    #   'Model': 'ov5647',
    #   'Rotation': 0},
    #  {'Id': '/base/scb/pcie@7d500000/pci@0,0/usb@0,0-1.3:1.0-291a:3369',
    #   'Location': 2,
    #   'Model': 'Anker PowerConf C200: Anker Pow'}]
    if not camera_info:
        print('No cameras detected!')
        return

    if 'i2c' in camera_info[0]['Id']:
        # NOTE: lores has to be YUV420 on the Raspberry Pi 4 or lower.
        picam2.configure(
            picam2.create_video_configuration(
                main={"size": (1920, 1080), "format": "RGB888"},
                lores={"size": (1920, 1080), "format": "YUV420"},
            )
        )

        stream_encoder = MJPEGEncoder()
        stream_encoder.output = FileOutput(output)
        picam2.start_encoder(stream_encoder, name='lores')

        file_output_class = FileOutput
        video_encoder_class = H264Encoder
    else:
        # Section 4.4 - Configuring a USB Camera
        # - Supported formats are "MJPEG" or "YUYV".
        # - HW Encoders are not supported.
        # NOTE: The code in this section is largely untested and likely to fail.
        picam2.configure(
            picam2.create_video_configuration(main={"size": (1920, 1080), "format": "MJPEG"})
        )
        stream_encoder = JpegEncoder()
        stream_encoder.output = FileOutput(output)
        try:
            print('picam2.sensor_modes:')
            pprint(picam2.sensor_modes)
            picam2.start_encoder(stream_encoder, name='main')
        except ValueError:
            print('picam2.sensor_modes:')
            pprint(picam2.sensor_modes)
            picam2.configure(
                picam2.create_video_configuration(
                    main={
                        "size": (1920, 1080),
                        "format": "YUYV",
                    }
                )
            )
            picam2.start_encoder(stream_encoder, name='main')

    picam2.start()

    try:
        address = ('', 8091)
        server_ = StreamingServer(address, StreamingHandler)
        server_.serve_forever()
    except KeyboardInterrupt:
        print('Shutting down.')
    finally:
        picam2.stop()
        if saving_video:
            picam2.stop_encoder(video_encoder)
        picam2.stop_encoder(stream_encoder)


if __name__ == '__main__':
    main()
