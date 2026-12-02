FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements-container.txt ./
RUN pip install --no-cache-dir -r requirements-container.txt
COPY mail_container.py chat_agent.py chat_search.py mail_dates.py mail_provider.py gmail_local_index.py demo_exchange.py contacts.py attachment_selection.py catalog.py exchange_provider.py document_reader.py ./
RUN mkdir /data
CMD ["uvicorn", "mail_container:app", "--host", "0.0.0.0", "--port", "8080"]
