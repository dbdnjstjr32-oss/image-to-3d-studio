import sys
import os

repo_dir = r"C:\Users\dbdnj\Desktop\이미지  투3d\third_party\TripoSG"
sys.path.insert(0, repo_dir)

from triposg.pipelines.pipeline_triposg import TripoSGPipeline

print("Test 3: Repo ID with trust_remote_code=True")
try:
    pipe3 = TripoSGPipeline.from_pretrained('VAST-AI/TripoSG', trust_remote_code=True)
    print("Success trust_remote_code")
except Exception as e:
    import traceback
    traceback.print_exc()
    print(f"Failed trust_remote_code: {e}")
