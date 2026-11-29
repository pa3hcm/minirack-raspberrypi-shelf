# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
# oled-status: Pi + Docker status on a small SSD1306 OLED.
# Build on the Pi itself (arm64), or cross-build:
#   docker buildx build --platform linux/arm64 -t oled-status .
FROM alpine:3.24

# Pillow and libgpiod v2 bindings come from Alpine packages, so nothing needs
# compiling; luma.oled and the Docker SDK are pure Python.
RUN apk add --no-cache python3 py3-pip py3-pillow py3-libgpiod tzdata \
 && pip install --no-cache-dir --break-system-packages \
      "luma.oled>=3.13,<4" "docker>=7,<8" \
 && rm -rf /root/.cache

WORKDIR /opt/oled-status
COPY app/ app/

ENV PYTHONUNBUFFERED=1
CMD ["python3", "-m", "app.main"]
