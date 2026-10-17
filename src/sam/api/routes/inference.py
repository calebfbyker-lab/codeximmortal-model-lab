"""Generation through SAM's own checkpoint, when one is configured."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from sam.inference.adapter import InferenceAdapter, InferenceError, InferenceNotConfigured, InferenceUnavailable
from ..dependencies import require_auth

router = APIRouter(prefix="/inference", tags=["inference"], dependencies=[Depends(require_auth)])


class GenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4096)
    max_new_tokens: int = Field(default=32, ge=1, le=256)


class GenerateResult(BaseModel):
    text: str
    model: str


def _adapter(request: Request) -> InferenceAdapter:
    return request.app.state.inference


@router.post("/generate", response_model=GenerateResult,
             summary="Generate text with SAM's own checkpoint")
def generate(body: GenerateRequest, request: Request):
    adapter = _adapter(request)
    try:
        text = adapter.generate(body.prompt, body.max_new_tokens)
    except InferenceNotConfigured as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except InferenceUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except InferenceError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    return GenerateResult(text=text, model=adapter.model_label())
