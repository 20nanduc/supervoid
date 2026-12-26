FROM docker.io/library/python@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONPATH=/app/backend/src
WORKDIR /app
COPY requirements.txt .
RUN python -m pip --isolated install --no-cache-dir --index-url https://pypi.org/simple --only-binary=:all: -r requirements.txt && python -m pip check
COPY wheelhouse/ /app/wheelhouse/
COPY offline-requirements.txt /app/
RUN python -m pip --isolated install --no-index --find-links /app/wheelhouse --require-hashes -r /app/offline-requirements.txt && python -m pip check
COPY backend/ /app/backend/
COPY dist/ /app/dist/
COPY assets.json asset_loader.py container_app.py catalog_manifest.py objective_catalog.json provision.py database.py test_container.py local_auth.py auth_admin.py test_auth_transport.py test_instance_host.py /app/
USER 10001:10001
CMD ["python","-B","container_app.py"]
