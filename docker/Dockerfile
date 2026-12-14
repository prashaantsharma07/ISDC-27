# Optional container for the ground station's web roles. Docker on Windows/macOS cannot see USB
# radios or capture cards, so there it is only good for the MISSION role (it needs neither).
# Native install (install.ps1 / install.sh) is the normal way on every OS.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 GS_NO_BROWSER=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# web roles only: the camera roles' AI packages (PyTorch etc.) stay out of the image
RUN pip install --no-cache-dir numpy opencv-python-headless psutil pymavlink pyserial pandas
COPY teammars_platform /app/teammars_platform
COPY ground_station /app/ground_station
WORKDIR /app/ground_station
EXPOSE 8080/tcp 47800/udp
ENTRYPOINT ["python", "gs.py"]
CMD ["mission", "--skip-check"]
