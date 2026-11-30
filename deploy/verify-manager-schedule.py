from students_life.celery import app

for name, entry in app.conf.beat_schedule.items():
    if "lead" in name or "weekly" in name:
        print(name, entry["task"], entry["schedule"])
