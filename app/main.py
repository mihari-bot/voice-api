import json
import logging
import os
import functools
import asyncio
from dataclasses import dataclass
from typing import Dict, List, Optional
from fastapi import FastAPI, HTTPException, Security, status, Depends, Request
from fastapi.security import APIKeyHeader
from fastapi.responses import Response
from pydantic import BaseModel
from rich.logging import RichHandler
import anyio
from .tts.mlx import MLXTTS
from .utils.voicedef import VoicedefManager

# Setup logging
logging.basicConfig(
    level="INFO",
    format="%(message)s",
    datefmt="[%X]",
    handlers=[RichHandler(rich_tracebacks=True)]
)
logger = logging.getLogger("voice-api")

# Unify uvicorn and fastapi logging
for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
    _logger = logging.getLogger(name)
    _logger.handlers = [RichHandler(rich_tracebacks=True)]
    _logger.propagate = False

# Load configuration
CONFIG_PATH = "config.json"
if not os.path.exists(CONFIG_PATH):
    logger.error(f"Config file not found: {CONFIG_PATH}")
    raise FileNotFoundError(f"Config file not found: {CONFIG_PATH}")

with open(CONFIG_PATH, "r") as f:
    config = json.load(f)

api_keys: List[str] = config.get("api_keys", [])
provider = config.get("provider", "mlx")
model_id = config.get("model_id")
generation_workers = int(
    os.getenv(
        "VOICE_API_GENERATION_WORKERS",
        os.getenv(
            "VOICE_API_MAX_CONCURRENT_GENERATIONS",
            str(config.get("generation_workers", config.get("max_concurrent_generations", 1))),
        ),
    )
)
generation_queue_size = int(
    os.getenv("VOICE_API_GENERATION_QUEUE_SIZE", str(config.get("generation_queue_size", 100)))
)

# Initialize VoicedefManager
voicedef_url = config.get("voicedef_url", "https://github.com/mihari-bot/voicedef")
voicedef_local_path = config.get("voicedef_local_path")
voicedef_manager = VoicedefManager(logger=logger)

# Sync remote voicedef
if voicedef_url:
    voicedef_manager.sync_remote(voicedef_url)

# Load roles
roles: Dict[str, Dict[str, str]] = voicedef_manager.load_roles(local_path=voicedef_local_path)

# Initialize TTS backend
if provider == "mlx":
    tts_backend = MLXTTS(logger=logger, model_id=model_id)
else:
    logger.error(f"Unsupported provider: {provider}")
    raise ValueError(f"Unsupported provider: {provider}")

app = FastAPI(title="Mihari-bot Voice API")
generation_limiter = anyio.CapacityLimiter(generation_workers)
generation_queue: asyncio.Queue["GenerationJob"] = asyncio.Queue(maxsize=generation_queue_size)
generation_worker_tasks: List[asyncio.Task] = []

# Authentication dependency
api_key_header = APIKeyHeader(name="Authorization", auto_error=False)

def verify_api_key(api_key: str = Security(api_key_header)):
    if api_key and api_key.startswith("Bearer "):
        api_key = api_key[7:]
    
    if api_key in api_keys:
        return api_key
    
    logger.warning(f"Unauthorized access attempt")
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Invalid or missing API Key"
    )

class GenerateRequest(BaseModel):
    text: str
    role: str


@dataclass(frozen=True)
class GenerationJob:
    future: asyncio.Future
    text: str
    ref_text: str
    ref_audio_path: str
    lang_code: str


async def generation_worker(worker_id: int) -> None:
    while True:
        job = await generation_queue.get()
        try:
            if job.future.cancelled():
                continue
            audio_bytes, metrics = await anyio.to_thread.run_sync(
                functools.partial(
                    tts_backend.generate,
                    text=job.text,
                    ref_text=job.ref_text,
                    ref_audio_path=job.ref_audio_path,
                    lang_code=job.lang_code,
                ),
                limiter=generation_limiter,
            )
            if not job.future.cancelled():
                job.future.set_result((audio_bytes, metrics))
        except asyncio.CancelledError:
            if not job.future.cancelled():
                job.future.cancel()
            raise
        except Exception as e:
            if not job.future.cancelled():
                job.future.set_exception(e)
        finally:
            generation_queue.task_done()


@app.on_event("startup")
async def startup() -> None:
    generation_worker_tasks.clear()
    for worker_id in range(max(1, generation_workers)):
        generation_worker_tasks.append(asyncio.create_task(generation_worker(worker_id)))


@app.on_event("shutdown")
async def shutdown() -> None:
    for task in generation_worker_tasks:
        task.cancel()
    if generation_worker_tasks:
        await asyncio.gather(*generation_worker_tasks, return_exceptions=True)


@app.post("/generate")
async def generate_voice(request_body: GenerateRequest, request: Request, _ = Depends(verify_api_key)):
    # Check if role exists
    if request_body.role not in roles:
        logger.error(f"Role not found: {request_body.role}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Role '{request_body.role}' not found."
        )
    
    role_config = roles[request_body.role]
    ref_audio = role_config.get("ref_audio")
    ref_text = role_config.get("ref_text")
    role_lang_code = role_config.get("lang_code")
    if not isinstance(role_lang_code, str) or not role_lang_code:
        role_lang_code = "zh"
    
    if not ref_audio or not ref_text or not os.path.exists(ref_audio):
        logger.error(f"Invalid configuration for role '{request_body.role}'")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal role configuration error."
        )

    try:
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        job = GenerationJob(
            future=future,
            text=request_body.text,
            ref_text=ref_text,
            ref_audio_path=ref_audio,
            lang_code=role_lang_code,
        )
        try:
            generation_queue.put_nowait(job)
        except asyncio.QueueFull:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Generation queue is full. Please retry later.",
            )

        audio_bytes, metrics = await future
        
        client_ip = request.client.host if request.client else "unknown"
        logger.info(
            f"Voice generated for IP: {client_ip} | "
            f"Duration: {metrics['duration_sec']}s | "
            f"Peak Memory: {metrics['peak_memory_mb']}MB"
        )
        
        return Response(
            content=audio_bytes, 
            media_type="audio/wav",
            headers={
                "X-Generation-Time": f"{metrics['duration_sec']}s",
                "X-Peak-Memory": f"{metrics['peak_memory_mb']}MB"
            }
        )
    except Exception as e:
        logger.exception("Error during voice generation")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@app.get("/roles")
async def get_roles(_ = Depends(verify_api_key)):
    """List available roles."""
    return list(roles.keys())


@app.get("/health")
async def health_check():
    return {"status": "ok"}
