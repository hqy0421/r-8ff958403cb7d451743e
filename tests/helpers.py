def observation(ticket, elapsed=50, compute=4, blocking=0, transfer=2500, **conditions):
    baseline = {
        "agent": "Local Chromium test fixture",
        "platform": "Win32",
        "language": "en-GB",
        "zone": "Europe/London",
        "width": 1280,
        "height": 813,
        "dpr": 1,
        "threads": 8,
        "memory": 8,
        "visibility": "visible",
        "network": {"type": "4g", "rtt": 0, "downlink": 10, "saveData": False},
        "reducedMotion": False,
        "timeOrigin": 1700000000000,
    }
    baseline.update(conditions)
    start = 100
    end = start + elapsed
    marks = [
        ("start", start), ("module-ready", start + 1),
        ("data-ready", start + 2), ("computed", start + 2 + compute),
        ("committed", start + 3 + compute), ("presented", end),
    ]
    return {
        "scene": ticket["scene"],
        "build": ticket["build"],
        "conditions": baseline,
        "timeline": {
            "start": start, "end": end, "supported": True,
            "marks": [{"name": name, "time": when} for name, when in marks],
            "tasks": [{"name": "self", "start": start - 50, "duration": 50 + blocking}]
                if blocking else [],
            "resources": [{
                "path": "/assets/specimen/" + ticket["build"] + ".js",
                "initiator": "script", "protocol": "http/1.1",
                "start": start, "end": start + 1, "duration": 1,
                "transfer": transfer, "encoded": transfer, "decoded": transfer,
            }],
        },
        "frames": {"first": end - 3, "second": end - 1},
        "output": {"shown": 10, "shipments": 1500, "weight": 300000, "first": "3", "last": "8"},
        "navigation": {"type": "navigate", "responseStart": 1, "responseEnd": 3,
                       "domInteractive": 20, "encodedBodySize": 1300},
    }


