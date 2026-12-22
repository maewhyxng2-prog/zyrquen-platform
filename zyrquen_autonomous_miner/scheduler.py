from concurrent.futures import ThreadPoolExecutor, as_completed


def run_parallel(items, worker, max_workers=4):
    if max_workers < 1:
        raise ValueError("max_workers must be positive")

    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(worker, item): item
            for item in items
        }

        for future in as_completed(futures):
            item = futures[future]
            try:
                results.append({
                    "input": item,
                    "status": "COMPLETED",
                    "result": future.result(),
                })
            except Exception as exc:
                results.append({
                    "input": item,
                    "status": "ERROR",
                    "error": repr(exc),
                })

    return results
