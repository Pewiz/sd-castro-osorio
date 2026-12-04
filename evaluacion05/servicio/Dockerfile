FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY proto/ proto/
# Los stubs se generan aquí, desde el contrato. No hay que correr generar.sh a mano.
RUN python -m grpc_tools.protoc -I proto --python_out=. --grpc_python_out=. proto/juegos.proto
COPY *.py ./
ENV PYTHONUNBUFFERED=1
