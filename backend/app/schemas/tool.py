from typing import Any, Callable
from pydantic import BaseModel

class Tool(BaseModel):
    """工具定义"""
    name: str
    description: str
    parameters: dict
    func: Callable

    class Config:
        arbitrary_types_allowed = True  # 允许 Callable