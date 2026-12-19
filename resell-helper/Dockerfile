FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Seoul
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# config/ 와 data/ 는 docker-compose에서 서버 폴더와 연결해 재시작해도 남게 한다.
EXPOSE 8000
# 진행 상황·감시 작업을 메모리에 두므로 workers는 반드시 1
CMD ["uvicorn", "web.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
