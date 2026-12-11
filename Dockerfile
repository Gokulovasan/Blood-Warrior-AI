FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 5000
# seed.py loads demo data only into an empty database
CMD ["sh","-c","python seed.py && gunicorn -b 0.0.0.0:5000 run:app"]
