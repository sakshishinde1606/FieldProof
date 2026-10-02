"""Run the offline synthetic scenario ranking benchmark."""

import json

from app.services.scenario_benchmarks import benchmark_scenarios

if __name__ == "__main__":
    print(json.dumps(benchmark_scenarios(), indent=2, sort_keys=True))
