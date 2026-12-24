# ScopeCreep

A planned collaboration feature turns into three tickets for presence, live cursors and avatars. Did engineering break down a requirement, or did the release just get bigger?

I built this Python prototype to help a team ask that question during planning. [Compare the sample requirements](data/sample_prd.json) with [the tickets](data/sample_tickets.json) and [the example report](data/sample_drift_report.json).

## Where I’d draw the line

The [drift engine](app/drift_engine.py) combines a [text comparison](app/semantic_analyzer.py) with [changes in delivery pace](app/velocity_tracker.py). It starts with a similarity threshold of 0.45. Different wording can describe the same work. A spike in estimated effort can also reflect something the team learned.

I’d show the requirement and ticket together and ask the owner to classify the change. I would measure how often the team dismisses an alert before connecting this to a live ticket system. Estimated savings would be premature. The included examples use sample data.

## Run locally

Use a Python 3.11 virtual environment and run from the repository root.

```sh
python -m pip install -r requirements.txt
python -m pytest tests/test_drift_engine.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

[API routes](app/main.py) · [Local API explorer](http://127.0.0.1:8000/docs) · [Tests](tests/test_drift_engine.py)
