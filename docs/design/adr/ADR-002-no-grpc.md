# ADR-002: REST + SSE over gRPC for all hackathon interfaces

Status: accepted · Date: 2026-08-03

## Context

The question was raised whether ProcureGraph should use gRPC. The system is a modular
monolith (FastAPI) with a browser frontend (React), mock provider endpoints, and two
external rails (Rain REST API, x402-over-HTTP on Monad). The demo's hero surface is a live
event timeline streamed to the browser.

## Decision

No gRPC anywhere in the hackathon build.

- Browser ↔ backend: REST (JSON, OpenAPI-generated types) + Server-Sent Events for the
  live timeline. gRPC in browsers requires grpc-web plus an Envoy/proxy layer — extra
  moving parts, zero judge-visible benefit.
- x402 is HTTP-native by definition (402 status + headers). Rain's public API is REST.
  Provider mocks must speak plain HTTP to be x402-payable.
- Inside a monolith there is no network boundary to serialize across; ports are Python
  interfaces, not RPC.

## Consequences

- One protocol stack (HTTP/JSON) end to end; OpenAPI schema generates the TypeScript
  client, keeping frontend/backend types in lockstep.
- If ProcureGraph later splits into services (post-hackathon), gRPC becomes a candidate
  for internal service-to-service calls (scorer, verifier) where its contract-first,
  low-latency profile pays off. That is explicitly deferred.
