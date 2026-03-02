# Usamos una versión oficial y ligera de Python
FROM python:3.11-slim

# Le decimos a Docker que todo el trabajo se hará en la carpeta /app dentro del contenedor
WORKDIR /app

# Copiamos el archivo de dependencias y las instalamos
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiamos nuestro código principal
COPY main.py .

# Exponemos el puerto por donde se comunicará el ascensor
EXPOSE 8000

# Comando para iniciar el servidor en modo producción (sin recargas automáticas)
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]