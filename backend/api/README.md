# API SINDIA — découpage

```
backend/
  main.py                 # app = create_app()
  app/
    factory.py            # FastAPI + middleware + include_router
    lifespan.py
    errors.py
  api/
    _deps.py              # imports partagés
    schemas.py            # tous les Body/BaseModel
    routers/<domaine>.py  # APIRouter (enregistrement des routes)
    handlers/<domaine>/
      <fonction>.py       # un fichier = un handler de route
```

Domaines : `assist`, `auth`, `billing`, `cad`, `causality`, `chat`, `code`,
`documents`, `exploration`, `health`, `llm`, `mcp`, `media_io`, `memory`,
`perception`, `sessions`, `system`, `tools`, `workflows`, `world`.
