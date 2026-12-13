# The model gateway (step 7.5). Built from the sandbox image, so it downloads nothing new.
# Build from v2/:  scripts/build_sandbox.sh
FROM adlc-sandbox-fixtures
COPY app.py /srv/gateway.py
USER 1000:1000
CMD ["python", "/srv/gateway.py"]
