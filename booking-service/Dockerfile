FROM python:3.12-slim

WORKDIR /app

COPY booking-service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto ./proto
RUN mkdir -p generated
RUN python -m grpc_tools.protoc -I./proto --python_out=./generated --grpc_python_out=./generated ./proto/flight.proto

COPY booking-service/alembic.ini ./alembic.ini
COPY booking-service/alembic ./alembic
COPY booking-service/app ./app

ENV PYTHONPATH=/app:/app/generated

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8080"]