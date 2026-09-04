# Alpha Sentinel seller-only x402 host.
# Holds X402_PAY_TO_ADDRESS + facilitator URL. NEVER EVM_PRIVATE_KEY.
FROM python:3.13-slim

WORKDIR /app

COPY engineer/requirements-seller.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY engineer/app.py engineer/x402_config.py engineer/x402_gate.py engineer/snapshot.py /app/

ENV PYTHONUNBUFFERED=1
EXPOSE 8080

# Refuse to boot if a spend key leaked into this process.
CMD ["sh", "-c", "if [ -n \"$EVM_PRIVATE_KEY\" ]; then echo 'REFUSING: EVM_PRIVATE_KEY must not be set on the seller host' >&2; exit 1; fi; exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8080}"]
