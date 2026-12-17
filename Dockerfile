FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN --mount=type=secret,id=ca,target=/run/build-ca.pem if [ -f /run/build-ca.pem ]; then export PIP_CERT=/run/build-ca.pem; fi; pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn","app.main:app","--host","0.0.0.0"]
