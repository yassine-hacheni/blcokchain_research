FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
RUN useradd -m sim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /app/results/s1 /app/results/s2 /app/results/s3 /app/results/figures \
             /app/results/s1_audit /app/results/s1_tamper /app/results/s1_queue \
             /app/results/s2_profiles /app/results/s2_reputation /app/results/sensitivity \
             /app/results/api && chown -R sim:sim /app/results
USER sim
