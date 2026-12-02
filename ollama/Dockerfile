ARG BUILD_FROM=docker.io/library/ubuntu:24.04
FROM $BUILD_FROM

# Install minimal runtime and update dependencies (no recommends to keep image.tar small)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    jq \
    libgomp1 \
    libopenblas0 \
    libvulkan1 \
    python3 \
    tar \
    zstd \
    && rm -rf /var/lib/apt/lists/*

ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    NVIDIA_VISIBLE_DEVICES=all

EXPOSE 11434

COPY webui /webui
COPY run.sh /
RUN chmod a+x /run.sh
ENTRYPOINT [ "/run.sh" ]
