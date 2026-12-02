# Security Policy

## Supported versions

Security fixes target the latest `main` revision.

## Reporting

Do not open a public issue for a vulnerability that exposes credentials, personal data or privileged operations. Send a private report to the repository maintainer with:

- affected revision
- reproduction steps
- expected and actual behavior
- possible impact
- suggested mitigation, if known

Do not include real user data, production database exports or live secrets in a report.

## Deployment baseline

The Compose defaults are intended for local development. Before exposing the service:

- set unique MySQL, JWT and AI service secrets
- replace generated development passwords
- terminate TLS at a trusted reverse proxy
- restrict MySQL and API ports to trusted networks
- review Dify application permissions and knowledge-base access
- configure backup, audit retention and monitoring
- remove or rotate any test account before production use

The application and its data generator intentionally contain no production credentials or real customer records.
