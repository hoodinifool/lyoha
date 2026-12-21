FROM python:3.11-slim
RUN pip install --no-cache-dir torch==2.5.1 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir flask==3.1.0 numpy==2.1.3 waitress==3.0.2
RUN pip install --no-cache-dir num2words==0.5.14
COPY server.py years.py speech_links.py /app/
WORKDIR /app
EXPOSE 5000
CMD ["waitress-serve", "--host=0.0.0.0", "--port=5000", "--threads=2", "server:app"]
