---
name: dockerize-service
description: Containerize a Python service with a small, cache-friendly, non-root Dockerfile
version: 1.0.0
---

# Dockerize Service Skill

## When to use
Asked to containerize an app/service, write a Dockerfile, or prep a service
for deployment.

## Process
1. Identify the runtime and entry point before writing anything.
2. Multi-stage build: builder stage installs deps, final stage copies only
   what runs. Pin the base image tag.
3. Copy dependency manifests first, install, then copy source — keeps layer
   cache effective.
4. Run as a non-root user; expose only the needed port; add a HEALTHCHECK.
5. Write a .dockerignore (at minimum: .git, .venv, __pycache__, .env).

## Output
Dockerfile + .dockerignore in the service root, and a one-line build/run
command pair in the result summary.
