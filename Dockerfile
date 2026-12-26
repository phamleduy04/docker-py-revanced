# CI caches this stage where pull requests can read it, so it must never copy project files such as .env or the keystore.
FROM nikhilbadyal/docker-py-revanced-base AS runtime

# Copy and install Python dependencies
COPY requirements.txt .
# CloakBrowser ships its own Chromium, but Playwright still needs OS libraries in slim Docker images.
# Do not run CloakBrowser's Chromium installer during multi-arch builds because arm64 builds execute under QEMU and can segfault while probing the downloaded browser.
# Playwright's bundled Node binary links against libatomic, which the slim Trixie base image does not ship.
RUN apt-get -qq update && \
    apt-get -qq -y --no-install-recommends install libatomic1 && \
    rm -rf /var/lib/apt/lists/* && \
    python -m pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt && \
    python -m playwright install-deps chromium


# Copy entrypoint script
COPY ./entrypoint /entrypoint
RUN sed -i 's/\r$//g' /entrypoint && chmod +x /entrypoint

# Set the default command to run the entrypoint script
CMD ["bash","/entrypoint"]

FROM runtime

# Copy application code
COPY . ${APP_HOME}
