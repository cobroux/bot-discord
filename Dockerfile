FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY paf_ia_mcp.py birthdays.py assistant.py ./
# La base SQLite et les pièces jointes vivent dans /data (volume monté à l'extérieur)
ENV DATA_DIR=/data MCP_TRANSPORT=http PORT=8000
CMD ["python", "paf_ia_mcp.py"]
