FROM python:3.11-slim

WORKDIR /app

# Copy package definition first to leverage Docker layer caching
COPY pyproject.toml README.md ./
COPY config/ ./config/
COPY src/ ./src/

RUN pip install --no-cache-dir .

EXPOSE 8501

CMD ["streamlit", "run", "src/app.py", "--server.address=0.0.0.0", "--server.port=8501"]