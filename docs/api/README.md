# CLOAK API v1

`openapi.json` is generated from the code (`tools/gen-openapi.sh`); don't edit it by hand.
While `cloakd` runs, the same reference is browsable at http://127.0.0.1:8470/api/v1/docs.

Authentication: `Authorization: Bearer <token>` from `POST /auth/setup` (first run) or
`POST /auth/login`. Event stream: `ws://127.0.0.1:8470/api/v1/events?token=<token>`.
