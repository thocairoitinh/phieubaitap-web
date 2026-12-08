FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DESKTOP_APP=False \
    ACTIVE_LANGUAGES=en,vi \
    TTS_STATIC_ONLY=True \
    TTS_CDN_BASE_URL=https://thocairoitinh.github.io/phieubaitap-audio \
    USE_MOCK_DATA=True \
    DONATE_QR_IMAGE_URL=/static/img/donate-qr.jpg \
    PORT=8000

WORKDIR /app

COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt

COPY main.py ./
COPY core ./core
COPY ai_engine ./ai_engine
COPY analytics ./analytics
COPY auth ./auth
COPY monitor ./monitor
COPY print_engine ./print_engine
COPY seo ./seo
COPY templates ./templates
COPY static ./static
COPY data/mock_worksheet.json data/sgk_catalog.json data/curriculum_blueprint.json data/vietnam_exam_blueprints.json data/curriculum_bundle.json.gz ./data/
COPY scripts/curriculum_bundle.py ./scripts/

RUN mkdir -p /app/static/audio/cache /app/databases/en /app/databases/vi && \
    python scripts/curriculum_bundle.py --build

EXPOSE 8000

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
