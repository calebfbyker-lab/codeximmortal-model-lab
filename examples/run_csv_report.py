import json
from sam.runtime.store import TaskStore
from sam.runtime.coordinator import Coordinator, HandlerSpec
from sam.tools.csv_report import import_csv


def main():
    key = import_csv("examples/csv_expenses.csv")
    store = TaskStore("runs/csv-demo/tasks.sqlite3")
    task = store.create_task({"operation": "csv_report", "input_id": key}, idempotency_key="csv-report:" + key)
    registry = {"csv_report": HandlerSpec("sam.tools.csv_report:execute", "sam.tools.csv_report:verify", True)}
    Coordinator(store, registry, "runs/csv-demo/work").run_once()
    final = store.get_task(task.task_id)
    print(json.dumps({"state": final.state, "result": final.result, "error": final.error}, indent=2))


if __name__ == "__main__":
    main()
