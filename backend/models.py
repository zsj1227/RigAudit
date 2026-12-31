from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ApiConfig(BaseModel):
    provider: str = "deepseek"
    base_url: str = "https://api.deepseek.com/v1"
    api_key: str = ""
    text_model: str = "deepseek-chat"
    vision_model: str = ""


class BuildSlots(BaseModel):
    cpu: str = ""
    motherboard: str = ""
    gpu: str = ""
    ram: str = ""
    ssd: str = ""
    psu: str = ""
    cooler: str = ""
    case: str = ""


class AuditRequest(BaseModel):
    title: str = "待评估整机方案"
    source_label: str = "手动输入"
    raw_text: str = ""
    slots: Optional[BuildSlots] = None
    quoted_price: Optional[int] = None
    user_budget: Optional[int] = None
    scenario: str = "gaming2k"
    custom_scenario: str = ""
    api_config: Optional[ApiConfig] = None


class LinkParseRequest(BaseModel):
    url_or_text: str
    api_config: Optional[ApiConfig] = None


class OcrRequest(BaseModel):
    image_base64: str
    filename: str = "screenshot.png"
    api_config: Optional[ApiConfig] = None


class TestApiRequest(BaseModel):
    api_config: ApiConfig


class PkRequest(BaseModel):
    reports: List[Dict[str, Any]] = Field(..., min_length=2, max_length=4)
    api_config: Optional[ApiConfig] = None


class ChatRequest(BaseModel):
    question: str
    report: Dict[str, Any]
    history: List[Dict[str, str]] = Field(default_factory=list)
    api_config: Optional[ApiConfig] = None
