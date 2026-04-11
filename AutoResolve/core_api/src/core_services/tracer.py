"""Langfuse v4 tracing for AutoResolve AI analysis pipeline."""

import os
from typing import Any

from src.helpers import get_logger

logger = get_logger(__name__)

_langfuse = None


def get_langfuse():
    """Return singleton Langfuse client, or None if not configured."""
    global _langfuse
    if _langfuse is not None:
        return _langfuse

    secret = os.environ.get("LANGFUSE_SECRET_KEY", "")
    public = os.environ.get("LANGFUSE_PUBLIC_KEY", "")
    host   = os.environ.get("LANGFUSE_BASE_URL", "https://cloud.langfuse.com")

    if not secret or not public:
        logger.info("Langfuse not configured — tracing disabled")
        return None

    try:
        from langfuse import Langfuse
        _langfuse = Langfuse(secret_key=secret, public_key=public, host=host)
        logger.info(f"Langfuse tracing enabled → {host}")
        return _langfuse
    except Exception as e:
        logger.warning(f"Langfuse init failed (tracing disabled): {e}")
        return None


class IncidentTrace:
    """
    Wraps a full incident analysis as a Langfuse v4 trace.

    All methods are safe no-ops when Langfuse is not configured.
    All context managers (span/generation) can also be used manually
    via .__enter__() / .__exit__() / .end() for non-with-block usage.
    """

    def __init__(self, incident_id: str, title: str, severity: str, service: str):
        self.incident_id = incident_id
        self.title       = title
        self.severity    = severity
        self.service     = service
        self._lf         = get_langfuse()
        self._ctx        = None

    def __enter__(self):
        if self._lf:
            try:
                self._ctx = self._lf.start_as_current_observation(
                    name="incident-analysis",
                    as_type="span",
                    input={
                        "incident_id": self.incident_id,
                        "title":       self.title,
                        "severity":    self.severity,
                        "service":     self.service,
                    },
                    metadata={"severity": self.severity, "service": self.service},
                )
                self._ctx.__enter__()
            except Exception as e:
                logger.warning(f"Langfuse trace start failed: {e}")
                self._ctx = None
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._ctx:
            try:
                self._ctx.__exit__(exc_type, exc_val, exc_tb)
                self._lf.flush()
            except Exception as e:
                logger.warning(f"Langfuse trace end failed: {e}")

    def update_output(self, data: dict):
        if self._lf and self._ctx:
            try:
                self._lf.set_current_trace_io(output=data)
            except Exception:
                pass

    def span(self, name: str, input_data: dict | None = None) -> "_ManualSpan":
        """Returns a span handle that supports both 'with' usage and manual .enter()/.end()."""
        return _ManualSpan(self._lf, name, "span", input_data or {})

    def generation(self, name: str, prompt: str, model: str) -> "_ManualSpan":
        """Returns a generation handle that supports both 'with' usage and manual .enter()/.end()."""
        return _ManualSpan(self._lf, name, "generation", prompt, model=model)


class _ManualSpan:
    """
    A span/generation that can be used as:
      - context manager:  with trace.span("x") as s: s.end({...})
      - manual:           s = trace.span("x"); s.__enter__(); ...; s.end({...})
    """

    def __init__(self, lf: Any, name: str, as_type: str, input_data: Any, model: str | None = None):
        self._lf       = lf
        self._name     = name
        self._as_type  = as_type
        self._input    = input_data
        self._model    = model
        self._ctx      = None

    # ── context manager protocol ──────────────────────────────────────────────
    def __enter__(self):
        self._do_enter()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._ctx:
            try:
                self._ctx.__exit__(exc_type, exc_val, exc_tb)
            except Exception:
                pass
        return False   # don't suppress exceptions

    # ── manual enter/end ──────────────────────────────────────────────────────
    def _do_enter(self):
        if not self._lf:
            return
        try:
            kwargs: dict[str, Any] = dict(
                name=self._name,
                as_type=self._as_type,
                input=self._input,
            )
            if self._model:
                kwargs["model"] = self._model
                kwargs["model_parameters"] = {"temperature": 0.2}
            self._ctx = self._lf.start_as_current_observation(**kwargs)
            self._ctx.__enter__()
        except Exception as e:
            logger.warning(f"Langfuse span [{self._name}] start failed: {e}")
            self._ctx = None

    def end(self, output: Any = None, usage: dict | None = None):
        """Update the span/generation output then close it."""
        if not self._lf or not self._ctx:
            return
        try:
            if self._as_type == "generation":
                upd_kwargs: dict[str, Any] = {}
                if output is not None:
                    upd_kwargs["output"] = output
                if usage:
                    upd_kwargs["usage_details"] = usage
                if upd_kwargs:
                    self._lf.update_current_generation(**upd_kwargs)
            else:
                if output is not None:
                    self._lf.update_current_span(output=output)
            self._ctx.__exit__(None, None, None)
            self._ctx = None
        except Exception as e:
            logger.warning(f"Langfuse span [{self._name}] end failed: {e}")
