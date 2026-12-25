# Builds the Linux desktop app (make deploy-linux, release.yml).
#
# PyInstaller can only build for the OS it runs on, so only the Linux build can
# run in Docker. Windows and macOS builds run on those hosts. Ubuntu 22.04 keeps
# glibc at 2.35, so the bundle also runs on older distributions than the host.
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV UV_PYTHON_INSTALL_DIR=/opt/python
ENV UV_PYTHON_PREFERENCE=only-managed
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

# binutils: PyInstaller reads shared-library dependencies with objdump.
# The X, EGL and NSS libraries let PyInstaller's Qt WebEngine hooks load Qt.
RUN apt-get update && apt-get install -y --no-install-recommends \
    binutils \
    ca-certificates \
    git \
    libasound2 \
    libdbus-1-3 \
    libegl1 \
    libfontconfig1 \
    libgbm1 \
    libgl1 \
    libglib2.0-0 \
    libnss3 \
    libx11-xcb1 \
    libxcb-cursor0 \
    libxcb-icccm4 \
    libxcb-image0 \
    libxcb-keysyms1 \
    libxcb-randr0 \
    libxcb-render-util0 \
    libxcb-shape0 \
    libxcb-xinerama0 \
    libxcb-xkb1 \
    libxcomposite1 \
    libxdamage1 \
    libxkbcommon-x11-0 \
    libxkbcommon0 \
    libxrandr2 \
    libxshmfence1 \
    libxtst6 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# The same uv and lock as the main image, plus the deploy group.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock .python-version /tmp/bobsim/
RUN cd /tmp/bobsim \
    && uv sync --locked --no-cache --no-dev --group deploy \
    && rm -rf /tmp/bobsim

# The workspace is mounted, and the container runs as the host user.
RUN git config --system --add safe.directory '*'

WORKDIR /workspace
CMD ["/bin/bash"]
