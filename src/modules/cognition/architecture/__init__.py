"""Architecture registry. Every architecture receives the same component implementation."""

from core.cognitive_config import CognitiveArchitectureConfig, ProcessingConfig
from modules.cognition.architecture.feedback import FeedbackArchitecture
from modules.cognition.architecture.hierarchical import HierarchicalArchitecture
from modules.cognition.architecture.parallel import ParallelArchitecture
from modules.cognition.architecture.pipeline import PipelineArchitecture


def build_architectures(processing: ProcessingConfig, config: CognitiveArchitectureConfig) -> dict:
    registry = {
        "pipeline": PipelineArchitecture(processing),
        "parallel": ParallelArchitecture(processing),
        "feedback": FeedbackArchitecture(processing, config.feedback_max_passes),
        "hierarchical": HierarchicalArchitecture(processing),
    }
    return {key: value for key, value in registry.items() if key in config.allowed}
