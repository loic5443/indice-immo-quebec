"""Independent HTTPS webhook service; shares the app's persistent database."""
from contextlib import asynccontextmanager
import os
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from data.database import DATABASE_PATH, initialize_database
from services.billing_service import BillingError, process_webhook, billing_config, professional_price, _provider
from services.billing_qa_api import router as sandbox_router
from services.legal_pages import router as legal_router


@asynccontextmanager
async def lifespan(app):
    initialize_database(DATABASE_PATH)
    from services.ai_capacity import log_totals
    log_totals(DATABASE_PATH)
    app.state.professional_offer_ready = False
    app.state.annual_ready=False
    try:
        config = billing_config()
        if config:
            await run_in_threadpool(professional_price, config, _provider(config))
            app.state.professional_offer_ready = True
            await run_in_threadpool(professional_price, config, _provider(config), DATABASE_PATH, True)
            app.state.annual_ready=True
    except BillingError:
        logging.getLogger('uvicorn.error').warning('Cenlio: professional catalog not available; checkout remains verified server-side.')
    import asyncio
    from contextlib import suppress
    from services.capacity_alert import monitor
    task=asyncio.create_task(monitor(DATABASE_PATH)) if os.environ.get('CENLIO_CAPACITY_EMAIL')=='1' else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(sandbox_router)
app.include_router(legal_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get('/_deployment/pro-offer')
def professional_offer_status():
    return {'available': bool(getattr(app.state, 'professional_offer_ready', False)),
            'annual_available': bool(getattr(app.state,'annual_ready',False)), 'annual_cents':199900, 'amount_cents': 19900, 'currency': 'cad', 'interval': 'month', 'new_dossiers': 5}


@app.get('/_deployment/document-import')
async def document_import_status():
    # Fixed fictional fixtures only. No user files or values are exposed here.
    from services.document_examples import import_readiness
    try:
        return await run_in_threadpool(import_readiness)
    except Exception:
        return JSONResponse({'text_pdf':False,'ocr_verified':False},status_code=503)


@app.post("/stripe/webhook")
async def webhook(request: Request):
    # Bound body buffering even when Content-Length is omitted.
    payload = bytearray()
    async for chunk in request.stream():
        payload.extend(chunk)
        if len(payload) > 1_000_000:
            return JSONResponse({"error": "payload_too_large"}, status_code=413)
    try:
        environment = dict(os.environ)
        # Provider events can be verified before the public purchase buttons open.
        if environment.get("IMMORADAR_STRIPE_WEBHOOK_ENABLED") == "1":
            environment["IMMORADAR_BILLING_ENABLED"] = "1"
        result = await run_in_threadpool(process_webhook, bytes(payload), request.headers.get("stripe-signature", ""), DATABASE_PATH, environment=environment)
    except BillingError as error:
        invalid = str(error) in {"Signature de paiement invalide.", "Mode de paiement incompatible."}
        # Provider/DB failures must be retried by Stripe, not acknowledged.
        return JSONResponse({"error": "invalid_event" if invalid else "processing_unavailable"}, status_code=400 if invalid else 503)
    except Exception:
        return JSONResponse({"error": "processing_unavailable"}, status_code=503)
    return {"status": result}
