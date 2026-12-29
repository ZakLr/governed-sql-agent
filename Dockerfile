FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY config ./config
COPY bench ./bench
COPY demo.py ./
RUN pip install --no-cache-dir . && python -c "import sys; sys.path.insert(0,'src'); from governed_sql.warehouse import build_warehouse; from governed_sql.config import DB_PATH; build_warehouse(DB_PATH)"
EXPOSE 8103
CMD ["uvicorn", "governed_sql.api:app", "--host", "0.0.0.0", "--port", "8103"]
