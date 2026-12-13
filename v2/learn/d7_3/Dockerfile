# Tiny example: the three habits of a sandbox image.
# Run: docker build -t d7-3 learn/d7_3 && docker run --rm --network none d7-3
FROM python:3.12-slim
# 1. everything is installed at BUILD time (the box will have no internet later)
RUN python -m venv /opt/tools
# 2. a normal user, not root
RUN useradd --create-home --uid 1000 agent
USER 1000:1000
# 3. a default command that only reports
CMD ["sh", "-c", "echo user=$(id -u) home=$HOME; touch /usr/x || echo 'cannot write to /usr'"]
