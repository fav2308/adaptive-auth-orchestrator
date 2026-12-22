"""Orla: a SYNTHETIC bank backend that consumes the adaptive auth orchestrator (ADR-0052).

Its own service, with its own database. It talks to the orchestrator only over HTTP
(``adapters.orchestrator_http``) and never imports it.
"""
