FROM ghcr.io/cirruslabs/flutter:stable

WORKDIR /app

# Pre-configura Git safe.directory para volúmenes montados desde Windows
RUN git config --global --add safe.directory /app \
    && git config --global --add safe.directory /sdks/flutter || true

ENV PUB_CACHE=/root/.pub-cache
ENV GRADLE_USER_HOME=/root/.gradle
