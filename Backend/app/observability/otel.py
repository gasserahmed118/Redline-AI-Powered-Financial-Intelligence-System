from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
_configured=False
def configure_otel():
    global _configured
    if not _configured:
        trace.set_tracer_provider(TracerProvider()); _configured=True
    return trace.get_tracer("redline")
