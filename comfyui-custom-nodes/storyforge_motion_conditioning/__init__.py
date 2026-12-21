from .nodes import NODE_CLASS_MAPPINGS as BODY_NODE_CLASS_MAPPINGS
from .nodes import NODE_DISPLAY_NAME_MAPPINGS as BODY_NODE_DISPLAY_NAME_MAPPINGS
from .facial import StoryForgeFacialExpressionSequence

NODE_CLASS_MAPPINGS = {
    **BODY_NODE_CLASS_MAPPINGS,
    "StoryForgeFacialExpressionSequence": StoryForgeFacialExpressionSequence,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    **BODY_NODE_DISPLAY_NAME_MAPPINGS,
    "StoryForgeFacialExpressionSequence": "StoryForge Facial Expression Sequence",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
