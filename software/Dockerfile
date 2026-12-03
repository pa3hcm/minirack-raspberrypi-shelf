# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
# oled-status: Pi + Docker status on a small SSD1306 OLED.
#
# Prebuilt by GitHub Actions for linux/arm64 and linux/arm/v7:
#   docker.io/pa3hcm/oled-status
# Or build it yourself, on the Pi or cross-built:
#   docker buildx build --platform linux/arm64 -t oled-status .
#
# Small and light on memory: only Alpine's python3, the libgpiod v2 bindings
# (button) and tzdata. The app itself uses the standard library only: it
# drives the SSD1306 directly over /dev/i2c-N and talks HTTP to the Docker
# API, so there is no pip, no Pillow, no luma.oled and no Docker SDK.
FROM alpine:3.24

RUN apk add --no-cache python3 py3-libgpiod tzdata

WORKDIR /opt/oled-status
COPY app/ app/

# The container runs with a read-only root filesystem, so compile the bytecode
# now (-OO: no docstrings, a little less memory).
RUN python3 -OO -m compileall -q app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

CMD ["python3", "-OO", "-m", "app.main"]
