# Multi-stage production container for BlockPay Django API
FROM python:3.12-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

# Install system dependencies (including libpq for PostgreSQL)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY requirements.txt /app/
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY . /app/

# Create logs directory
RUN mkdir -p /app/logs

# Collect static assets
RUN python manage.py collectstatic --noinput || true

# Expose HTTP port
EXPOSE 8000

# Run gunicorn WSGI server
CMD ["gunicorn", "BlockPay.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
