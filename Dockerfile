FROM openmodelica/openmodelica:v1.27.1-ompython

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV UV_PYTHON_INSTALL_DIR=/opt/python
ENV UV_PYTHON_PREFERENCE=only-managed
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

WORKDIR /workspace

# The pinned base image supplies omc. No additional OpenModelica apt packages are needed.
RUN rm /etc/apt/sources.list.d/openmodelica.list \
    && apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    patchelf \
    ca-certificates \
    curl \
    git \
    tzdata \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# uv installs the Python in .python-version and the exact packages in uv.lock.
# --locked fails the build if uv.lock no longer matches pyproject.toml.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock .python-version /tmp/bobsim/
RUN cd /tmp/bobsim \
    && uv sync --locked --no-cache \
    && rm -rf /tmp/bobsim

# Lite's solver needs the SUNDIALS 7 API. The base image has 5.4, inside OpenModelica.
# This is Ubuntu's own source package, because its binary package for this release is 5.8.
ARG SUNDIALS_SHA256=8ed409272af77e958d0ac02fd72199d8643063faf2aa61811e5c615d7db5cf8e
RUN curl -fL --retry 10 --retry-delay 5 -o /tmp/sundials.tar.xz \
        https://archive.ubuntu.com/ubuntu/pool/universe/s/sundials/sundials_7.1.1+dfsg1.orig.tar.xz \
    && echo "${SUNDIALS_SHA256}  /tmp/sundials.tar.xz" | sha256sum -c - \
    && mkdir /tmp/sundials && tar -xf /tmp/sundials.tar.xz -C /tmp/sundials --strip-components=1 \
    && cmake -S /tmp/sundials -B /tmp/sundials/build -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_LIBDIR=lib -DBUILD_STATIC_LIBS=OFF -DEXAMPLES_ENABLE_C=OFF -DEXAMPLES_INSTALL=OFF \
        -DBUILD_ARKODE=OFF -DBUILD_CVODES=OFF -DBUILD_IDA=OFF -DBUILD_IDAS=OFF -DBUILD_KINSOL=OFF \
    && cmake --build /tmp/sundials/build -j"$(nproc)" --target install \
    && ldconfig && rm -rf /tmp/sundials /tmp/sundials.tar.xz

# Pre-download the OpenModelica package index with a longer curl timeout.
# This avoids relying on OpenModelica's shorter internal curl timeout.
RUN mkdir -p /root/.openmodelica/libraries \
    && curl -fL \
        --retry-connrefused \
        --retry 10 \
        --retry-delay 5 \
        --connect-timeout 60 \
        --max-time 600 \
        -o /root/.openmodelica/libraries/index.json \
        https://libraries.openmodelica.org/index/v1/index.json

# Install the Modelica libraries expected by BobLib.
# The package index has already been cached above.
RUN printf '\
installPackage(Modelica, "4.1.0", exactMatch=true);\n\
installPackage(VehicleInterfaces, "2.0.2", exactMatch=true);\n\
getErrorString();\n' > /tmp/setup.mos \
    && omc /tmp/setup.mos \
    && rm /tmp/setup.mos

RUN git config --global --add safe.directory /workspace \
    && git config --global --add safe.directory /workspace/external/BobLib

CMD ["/bin/bash"]
