FROM python:3.12-slim
WORKDIR /app
COPY mcp_server.py products.json ./
ENV HOST=0.0.0.0 PORT=8403
EXPOSE 8403
HEALTHCHECK --interval=30s --timeout=3s CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8403/health',timeout=2).status==200 else 1)"
CMD ["python3", "mcp_server.py"]
