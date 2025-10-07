# NAH Systemd Start-up Script

Installation Instructions:
1. Install the GPS Package. See notes.
2. Create a Python Virtual Environment at `/home/nick/vanguard/.venv` using the system site packages:
   `python -m venv --system-site-packages /home/nick/vanguard/.venv`.
3. Install the desired `nah` version wheel to the virtual environment along with its dependencies.
4. Make dir `/home/nick/vanguard/nah`.
5. Copy `nah.service` to `/etc/systemd/system/nah.service`. 
6. Run `sudo systemctl daemon-reload`.
7. Enable the service with `sudo systemctl enable nah.service`. This makes it start automatically on start-up.
8. Manually start or stop the service with `sudo systemctl start nah.service` or `sudo systemctl stop nah.service`, respectively.

# GPS Time Systemd Start-up Script

Installation Instructions:
1. Install the [Nah Systemd Start-up Script](#nah-systemd-start-up-script) above.
2. Make dir `/home/nick/vanguard/update_time_gps`.
3. Copy `gps_time.service` to `/etc/systemd/system/gps_time.service`.
4. Run `sudo systemctl daemon-reload`.
5. Enable the service with `sudo systemctl enable gps_time.service`. This makes it start automatically on start-up.
6. Manually start or stop the service with `sudo systemctl start gps_time.service` or `sudo systemctl stop gps_time.service`, respectively.

# MJPEG Video Start-up Script

Installation Instructions:
1. Install the [Nah Systemd Start-up Script](#nah-systemd-start-up-script) above.
2. Copy `mjpeg_video.service` to `/etc/systemd/system/mjpeg_video.service`.
3. Run `sudo systemctl daemon-reload`.
4. Enable the service with `sudo systemctl enable mjpeg_video.service`. This makes it start automatically on start-up.
5. Manually start or stop the service with `sudo systemctl start mjpeg_video.service` or `sudo systemctl stop mjpeg_video.service`, respectively.
