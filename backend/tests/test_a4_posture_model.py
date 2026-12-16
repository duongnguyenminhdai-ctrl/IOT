import numpy as np
import pytest
import torch


def test_posture_mlp_9_to_7_probability_projection_and_interface():
    """
    Model A9 (9 POLAR classes) must project probabilities onto the exact 7-class interface
    via P_OTHER = P_running + P_jumping + P_stretching BEFORE argmax, keeping A -> B interface 7-dim.
    """
    from app.ai.posture_model import PostureMLP, project_polar9_probs_to_7

    model7 = PostureMLP(input_dim=28, num_classes=7)
    model9 = PostureMLP(input_dim=28, num_classes=9)

    x = torch.randn(4, 28)
    logits7 = model7(x)
    logits9 = model9(x)
    assert logits7.shape == (4, 7)
    assert logits9.shape == (4, 9)

    # POLAR 9-class alphabetical order:
    # 0:bending, 1:jumping, 2:lying, 3:running, 4:sitting, 5:squatting, 6:standing, 7:stretching, 8:walking
    probs9 = np.array(
        [[0.05, 0.22, 0.03, 0.25, 0.05, 0.05, 0.24, 0.06, 0.05]],
        dtype=np.float32,
    )
    # Note: standing=0.24 is highest single 9-class prob, BUT running+jumping+stretching = 0.25+0.22+0.06 = 0.53!
    probs7 = project_polar9_probs_to_7(probs9)
    assert probs7.shape == (1, 7)
    assert abs(float(probs7.sum()) - 1.0) < 1e-5
    # 7-class order: 0:STANDING, 1:WALKING, 2:BENDING, 3:SQUATTING, 4:SITTING, 5:LYING, 6:OTHER
    assert abs(float(probs7[0, 0]) - 0.24) < 1e-6  # STANDING
    assert abs(float(probs7[0, 6]) - 0.53) < 1e-6  # OTHER = 0.25 + 0.22 + 0.06
    assert int(np.argmax(probs7[0])) == 6          # Projection before argmax yields OTHER!
