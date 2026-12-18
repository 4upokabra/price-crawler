# Browsers and their system libraries come with the official Playwright image;
# the tag matches the playwright package version in requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.66.0-noble
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --break-system-packages -r requirements.txt
COPY scrapy.cfg pyproject.toml ./
COPY crawler crawler
COPY api api
COPY demoshop demoshop
COPY scheduler scheduler
USER pwuser
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
