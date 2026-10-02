from typing import Any

from fastapi import APIRouter, Depends

from app.api.dependencies import require_role
from app.models import User
from app.services.scenario_benchmarks import benchmark_scenarios

router = APIRouter(prefix="/benchmarks", tags=["benchmarks"])


@router.get("/scenarios")
def get_scenario_benchmark(_: User = Depends(require_role("analyst", "admin"))) -> dict[str, Any]:
    return benchmark_scenarios()
