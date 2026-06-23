import sys
import os

repo_dir = r"C:\Users\dbdnj\Desktop\이미지  투3d\third_party\TripoSG"
sys.path.insert(0, repo_dir)

from triposg.pipelines.pipeline_triposg import TripoSGPipeline

print("Test 5: Mock local directory")
try:
    weights_dir = "mock_weights"
    os.makedirs(weights_dir, exist_ok=True)
    
    # Write mock model_index.json
    with open(os.path.join(weights_dir, "model_index.json"), "w") as f:
        f.write('''{
  "_class_name": "TripoSGPipeline",
  "_diffusers_version": "0.30.3",
  "scheduler": [
    "triposg.schedulers.scheduling_rectified_flow",
    "RectifiedFlowScheduler"
  ]
}''')
    
    # Write mock scheduler config
    os.makedirs(os.path.join(weights_dir, "scheduler"), exist_ok=True)
    with open(os.path.join(weights_dir, "scheduler", "scheduler_config.json"), "w") as f:
        f.write("{}")

    print("Loading pipeline...")
    pipe5 = TripoSGPipeline.from_pretrained(weights_dir)
    print("Success Mock")
except Exception as e:
    import traceback
    traceback.print_exc()
    print(f"Failed Test 5: {e}")
