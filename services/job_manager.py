"""
services/job_manager.py
Thread-safe in-memory job tracker. The pipeline thread writes logs/progress here and
the /api/status endpoint reads them, so the dashboard shows REAL backend progress.
"""
import threading
import time
import uuid

STAGES = [
    "Initializing project",
    "Connecting to Ollama",
    "Generating AI script",
    "Creating metadata",
    "Generating voiceover",
    "Searching Pixabay videos",
    "Downloading stock clips",
    "Processing video",
    "Adding captions",
    "Rendering final MP4",
    "Generation completed",
]


class Job:
    def __init__(self, topic):
        self.id = uuid.uuid4().hex[:12]
        self.topic = topic
        self.status = "queued"       # queued | running | completed | failed
        self.stage_index = 0
        self.stage = STAGES[0]
        self.progress = 0.0          # 0..100
        self.logs = []
        self.error = None
        self.output_filename = None
        self.result = None
        self.created = time.time()
        self.finished = None
        self.lock = threading.Lock()

    def log(self, message, level="info"):
        with self.lock:
            self.logs.append({"t": time.strftime("%H:%M:%S"), "level": level, "msg": str(message)})

    def set_stage(self, index, progress=None):
        with self.lock:
            self.stage_index = index
            self.stage = STAGES[index]
            if progress is not None:
                self.progress = max(self.progress, float(progress))
        self.log(f"[{index + 1}/{len(STAGES)}] {STAGES[index]}...", "stage")

    def set_progress(self, progress):
        with self.lock:
            self.progress = max(self.progress, min(100.0, float(progress)))

    def to_dict(self):
        with self.lock:
            return {
                "job_id": self.id, "topic": self.topic, "status": self.status,
                "stage": self.stage, "stage_index": self.stage_index, "stage_count": len(STAGES),
                "progress": round(self.progress, 1), "logs": list(self.logs), "error": self.error,
                "output_filename": self.output_filename, "result": self.result,
            }


class JobManager:
    def __init__(self):
        self._jobs = {}
        self._lock = threading.Lock()

    def create(self, topic):
        job = Job(topic)
        with self._lock:
            self._jobs[job.id] = job
            # keep memory small: forget the oldest finished jobs
            finished = sorted((j for j in self._jobs.values() if j.finished), key=lambda j: j.finished)
            for old in finished[:-30]:
                self._jobs.pop(old.id, None)
        return job

    def get(self, job_id):
        with self._lock:
            return self._jobs.get(job_id)

    def running_job(self):
        with self._lock:
            for job in self._jobs.values():
                if job.status in ("queued", "running"):
                    return job
        return None


job_manager = JobManager()
