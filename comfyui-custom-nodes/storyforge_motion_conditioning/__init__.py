from .nodes import NODE_CLASS_MAPPINGS as BODY_NODE_CLASS_MAPPINGS
from .nodes import NODE_DISPLAY_NAME_MAPPINGS as BODY_NODE_DISPLAY_NAME_MAPPINGS
from .facial import StoryForgeFacialExpressionSequence
from .facial_rig import StoryForgeFacialMorphTargetSequence

NODE_CLASS_MAPPINGS = {
    **BODY_NODE_CLASS_MAPPINGS,
    "StoryForgeFacialExpressionSequence": StoryForgeFacialExpressionSequence,
    "StoryForgeFacialMorphTargetSequence": StoryForgeFacialMorphTargetSequence,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    **BODY_NODE_DISPLAY_NAME_MAPPINGS,
    "StoryForgeFacialExpressionSequence": "StoryForge Facial Expression Sequence",
    "StoryForgeFacialMorphTargetSequence": "StoryForge Facial Morph Target Sequence",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
