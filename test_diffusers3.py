import sys
import os

repo_dir = r"C:\Users\dbdnj\Desktop\이미지  투3d\third_party\TripoSG"
sys.path.insert(0, repo_dir)

from triposg.pipelines.pipeline_triposg import TripoSGPipeline
from huggingface_hub import snapshot_download

print("Test 4: snapshot_download then local from_pretrained")
try:
    weights_dir = "test_weights"
    snapshot_download(repo_id="VAST-AI/TripoSG", local_dir=weights_dir)
    print("Download finished")
    pipe4 = TripoSGPipeline.from_pretrained(weights_dir)
    print("Success with snapshot_download")
except Exception as e:
    import traceback
    traceback.print_exc()
    print(f"Failed Test 4: {e}")
