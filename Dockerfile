FROM python:3.12-slim-bookworm
WORKDIR /opt/panel
COPY panel/requirements.txt .
COPY build/panel-wheels /wheels
RUN python -m pip install --no-index --find-links=/wheels --no-cache-dir -r requirements.txt
COPY panel .
COPY frontend/dist static
COPY examples /seed/examples
COPY build/wheels /seed/wheels
CMD ["python","-m","uvicorn","main:app","--host","0.0.0.0","--port","8088","--no-access-log"]

