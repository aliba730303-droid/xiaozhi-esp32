# Build a pinned version of the XiaoZhi Node.js relay, then apply the Haj Ali compatibility patch.
FROM node:22-bookworm-slim

ARG SERVER_COMMIT=e60ce48202acd2689a1f4283f053ceec569aab5f

RUN apt-get update \
    && apt-get install -y --no-install-recommends git python3 ca-certificates grep \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN git init \
    && git remote add origin https://github.com/5ch4um1/xiaozhi-server-nodejs.git \
    && git fetch --depth 1 origin ${SERVER_COMMIT} \
    && git checkout --detach FETCH_HEAD

COPY server-integration/apply_gemini_38_live.py /tmp/apply_gemini_38_live.py
COPY server-integration/hajali_voice_prompt.fa.txt /app/hajali_voice_prompt.fa.txt
RUN python3 -m py_compile /tmp/apply_gemini_38_live.py \
    && python3 /tmp/apply_gemini_38_live.py /app \
    && node --check /app/app.js \
    && node --check /app/providers/gemini.js \
    && grep -q 'status: "device_response"' /app/providers/gemini.js \
    && grep -q 'gemini-3.8-live' /app/app.js \
    && npm ci --omit=dev \
    && rm -f /tmp/apply_gemini_38_live.py

COPY server-integration/start-fly.sh /app/start-fly.sh
RUN chmod +x /app/start-fly.sh

ENV HOST=0.0.0.0 \
    PORT=8080 \
    LLM_BACKEND=gemini \
    GEMINI_MODEL=gemini-3.8-live \
    GEMINI_VOICE=Charon

EXPOSE 8080
CMD ["/app/start-fly.sh"]
