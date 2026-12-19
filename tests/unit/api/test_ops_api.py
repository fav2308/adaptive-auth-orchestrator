from fastapi import Depends
from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS, DEMO_OPERATOR_KEYS
from orchestrator.api.ops import require_role
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.domain.operator import Operator, OperatorRole
from orchestrator.main import create_app


def _client() -> TestClient:
    app = create_app(build_runtime(Settings()))

    @app.get("/ops/test-finops-only")
    async def finops_only(
        operator: Operator = Depends(require_role(OperatorRole.FINOPS)),  # noqa: B008
    ) -> dict[str, str]:
        return {"operator_id": operator.operator_id}

    return TestClient(app)


def _auth(operator_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {DEMO_OPERATOR_KEYS[operator_id][1]}"}


def test_me_returns_the_operator_and_role() -> None:
    client = _client()
    for operator_id, (role, _) in DEMO_OPERATOR_KEYS.items():
        response = client.get("/ops/me", headers=_auth(operator_id))
        assert response.status_code == 200
        assert response.json() == {"operator_id": operator_id, "role": role}


def test_missing_or_consumer_key_is_401() -> None:
    client = _client()
    for headers in ({}, {"Authorization": f"Bearer {DEMO_API_KEYS['cards-app']}"}):
        response = client.get("/ops/me", headers=headers)
        assert response.status_code == 401
        assert response.json()["error"] == "UNAUTHENTICATED"
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_operator_key_does_not_open_the_consumer_api() -> None:
    response = _client().get("/v1/showback", headers=_auth("finops-demo"))
    assert response.status_code == 401


def test_wrong_role_is_403() -> None:
    client = _client()
    assert client.get("/ops/test-finops-only", headers=_auth("finops-demo")).status_code == 200
    response = client.get("/ops/test-finops-only", headers=_auth("analyst-demo"))
    assert response.status_code == 403
    assert response.json()["error"] == "FORBIDDEN"
